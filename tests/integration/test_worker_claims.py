"""Verify SKIP LOCKED while the first worker still owns the row lock."""
import asyncio
from datetime import datetime
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select

from database.models import (
    SevenTvRedemption, SevenTvSettings, TwitchReward, TwitchRewardRedemption,
    User, VipStealAttempt, VipStealSettings,
)
from services.seventv_service import _claim
from services import seventv_service as tv, vip_steal_service as vip
from services.reward_queue import STALE_AFTER, lock_claim, recover_failure
from services.vip_steal_service import _claim_attempt


async def enqueue(db, model, status):
    now = datetime(2025, 1, 1)
    user = User(twitch_user_id="911")
    db.add(user)
    await db.flush()
    if model is SevenTvRedemption:
        settings = SevenTvSettings(streamer_id=user.id, created_at=now, updated_at=now)
        db.add(settings)
        await db.flush()
        task = model(settings_id=settings.id, twitch_redemption_id="one", redeemed_at=now, status=status)
    else:
        settings = VipStealSettings(streamer_id=user.id, created_at=now, updated_at=now)
        reward = TwitchReward(streamer_id=user.id, twitch_reward_id="one", title="VIP", cost=100, is_enabled=True)
        db.add_all([settings, reward])
        await db.flush()
        redemption = TwitchRewardRedemption(
            reward_id=reward.id, user_id=user.id, streamer_id=user.id, redeemed_at=now,
        )
        db.add(redemption)
        await db.flush()
        task = model(settings_id=settings.id, redemption_id=redemption.id, user_id=user.id,
                     chance_percent=20, timeout_seconds=60, queued_at=now, status=status)
    db.add(task)
    await db.commit()
    return settings.id, task.id


@pytest.mark.parametrize("model,claim", [(SevenTvRedemption, _claim), (VipStealAttempt, _claim_attempt)])
@pytest.mark.parametrize("status", ["queued", "awaiting_fulfillment"])
async def test_only_one_worker_claims_task(pg_sessions, monkeypatch, model, claim, status):
    async with pg_sessions() as seed:
        settings_id, task_id = await enqueue(seed, model, status)

    async with pg_sessions() as first, pg_sessions() as second:
        assert await first.scalar(select(func.pg_backend_pid())) != await second.scalar(select(func.pg_backend_pid()))
        locked = asyncio.Event()
        release = asyncio.Event()
        commit = first.commit

        async def pause_before_commit():
            locked.set()
            await release.wait()
            await commit()

        monkeypatch.setattr(first, "commit", pause_before_commit)
        async with asyncio.timeout(5), asyncio.TaskGroup() as group:
            winner = group.create_task(claim(first, settings_id))
            await locked.wait()
            try:
                assert await claim(second, settings_id) is None
            finally:
                release.set()
        assert winner.result().id == task_id

    async with pg_sessions() as check:
        task = await check.get(model, task_id)
        assert task.status == "processing"
        assert task.processing_started_at is not None
        assert await claim(check, settings_id) is None


@pytest.mark.parametrize("model,claim", [(SevenTvRedemption, _claim), (VipStealAttempt, _claim_attempt)])
async def test_abandoned_claim_is_recovered_but_old_worker_cannot_resume(pg_sessions, model, claim):
    async with pg_sessions() as first, pg_sessions() as second:
        settings_id, task_id = await enqueue(first, model, "queued")
        abandoned = await claim(first, settings_id)
        row = await second.get(model, task_id)
        row.processing_started_at -= 2 * STALE_AFTER
        await second.commit()
        assert (await claim(second, settings_id)).id == task_id
        assert not await lock_claim(first, abandoned)


@pytest.mark.parametrize("kind", ["vip", "emote"])
@pytest.mark.parametrize("crash_at", ["mutation", "checkpoint", "confirmation", "lost_commit_reply"])
async def test_crash_after_remote_action(pg_sessions, kind, crash_at, monkeypatch):
    twitch = AsyncMock(spec=vip.TwitchVipApi)
    twitch.is_vip.return_value = False
    emotes = AsyncMock(spec=tv.SevenTvApi)
    emotes.get_emote.return_value = {"defaultName": "Smile"}
    emotes.get_set.return_value = {"emotes": {"items": []}}
    if kind == "vip":
        model, claim, effect = VipStealAttempt, _claim_attempt, twitch.add_vip
    else:
        model, claim, effect = SevenTvRedemption, _claim, emotes.add_emote

    async with pg_sessions() as db:
        settings_id, task_id = await enqueue(db, model, "queued")
        if kind == "vip":
            reward = await db.scalar(select(TwitchReward))
            reward.title = vip.REWARD_SPECS[0].title
        else:
            settings = await db.get(SevenTvSettings, settings_id)
            settings.emote_set_id = "set"
            job = await db.get(model, task_id)
            job.user_input = "https://7tv.app/emotes/603caa69fccf9c40e807ab87"
            db.add(TwitchReward(streamer_id=settings.streamer_id, twitch_reward_id="one",
                                title="7TV", cost=1, is_enabled=True))
        await db.commit()

    async def process(session, row):
        if kind == "vip":
            settings = await session.get(VipStealSettings, settings_id)
            await vip._process_attempt(session, settings, row, twitch, "911")
        else:
            settings = await session.get(SevenTvSettings, settings_id)
            reward = await session.scalar(select(TwitchReward))
            await tv._process(session, settings, row, reward, twitch, emotes, "911")

    async with pg_sessions() as worker:
        claimed = await claim(worker, settings_id)
        if crash_at in ("mutation", "confirmation"):
            interrupted = effect if crash_at == "mutation" else twitch.update_redemption
            interrupted.side_effect = asyncio.CancelledError()
            with pytest.raises(asyncio.CancelledError):
                await process(worker, claimed)
            interrupted.side_effect = None
        else:
            commit = worker.commit

            async def faulty_commit():
                if crash_at == "checkpoint" and effect.await_count:
                    raise ConnectionError("before commit")
                await commit()
                if crash_at == "lost_commit_reply" and twitch.update_redemption.await_count:
                    raise ConnectionError("after commit")

            with monkeypatch.context() as patch:
                patch.setattr(worker, "commit", faulty_commit)
                with pytest.raises(ConnectionError) as failure:
                    await process(worker, claimed)
            await recover_failure(worker, model, task_id, failure.value)
    async with pg_sessions() as restart:
        assert await claim(restart, settings_id) is None
        row = await restart.get(model, task_id)
        if crash_at in ("checkpoint", "lost_commit_reply"):
            assert row.status == ("needs_review" if crash_at == "checkpoint" else "completed")
            effect.assert_awaited_once()
            assert twitch.update_redemption.await_count == int(crash_at == "lost_commit_reply")
            return
        row.processing_started_at -= 2 * STALE_AFTER
        await restart.commit()
        retry = await claim(restart, settings_id)
        if crash_at == "mutation":
            assert retry is None
            await restart.refresh(row)
            assert row.status == "needs_review"
            twitch.update_redemption.assert_not_awaited()
        else:
            assert retry.id == task_id
            await process(restart, retry)
            assert retry.status == "completed"
            assert [call.args[-1] for call in twitch.update_redemption.await_args_list] == ["FULFILLED"] * 2
        assert await claim(restart, settings_id) is None
        effect.assert_awaited_once()
