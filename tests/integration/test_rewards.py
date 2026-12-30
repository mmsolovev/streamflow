from contextlib import nullcontext
from unittest.mock import AsyncMock, Mock, call

import pytest
from sqlalchemy import select

from database.models import User
from services import seventv_service as tv, vip_steal_service as vip


@pytest.fixture
async def rewards(pg_session, monkeypatch):
    streamer = User(twitch_user_id="101")
    pg_session.add(streamer)
    await pg_session.commit()
    api = AsyncMock(spec=vip.TwitchVipApi)
    roles = set()
    api.is_vip.side_effect = lambda channel, user: user in roles
    api.add_vip.side_effect = lambda channel, user: roles.add(user)
    api.remove_vip.side_effect = lambda channel, user: roles.discard(user)
    api.list_rewards.return_value = []
    api.create_reward.side_effect = lambda channel, title, cost, **kw: {"id": title, "cost": cost}
    api.update_reward.side_effect = lambda channel, key, **kw: {"id": key}
    api.list_unfulfilled.return_value = []
    for module in (tv, vip):
        monkeypatch.setattr(module, "resolve_primary_streamer_id", AsyncMock(return_value=streamer.id))
        monkeypatch.setattr(module, "get_streamer_access_token", AsyncMock(return_value="fake"))
        monkeypatch.setattr(module, "TwitchVipApi", Mock(return_value=api))
        monkeypatch.setattr(module, "AsyncSessionLocal", lambda: nullcontext(pg_session))
    monkeypatch.setattr(tv.app_settings, "SEVENTV_TOKEN", "fake")
    return api


def redemption(key, user, text=""):
    return {"id": key, "user": {"id": user, "login": "viewer" + user},
            "user_input": text, "redeemed_at": "2026-02-01T10:00:00Z"}


@pytest.fixture
async def play(pg_session, rewards):
    await vip.update_vip_settings(pg_session, {"pool_size": 1, "timeout_20_seconds": 15})
    assert (await vip.set_vip_enabled(pg_session, True))["mode"] == "fill"
    settings = await pg_session.scalar(select(vip.VipStealSettings))
    counter = 0

    async def attempt(user, key="base", roll=20):
        nonlocal counter
        counter += 1
        rows = await vip._sync_rewards(pg_session, settings, rewards, "101")
        rewards.list_unfulfilled.return_value = [{}, redemption(str(counter), user)]
        args = (pg_session, settings, {key: rows[key]}, rewards, "101")
        assert await vip._ingest_redemptions(*args) == 1
        assert await vip._ingest_redemptions(*args) == 0
        claimed = await vip._claim_attempt(pg_session, settings.id)
        assert claimed.status == "processing"
        await vip._process_attempt(pg_session, settings, claimed, rewards, "101", roll=roll)
        return claimed

    return attempt


async def test_vip_pool_transfer(pg_session, play, rewards):
    assert (await play("2", "steal_20")).status == "refunded"
    assert (await play("2")).status == "completed"
    assert (await play("3")).status == "refunded"
    assert (await play("2", "steal_20")).status == "refunded"
    assert (await play("3", "steal_20", 20)).status == "completed"
    rewards.remove_vip.assert_awaited_once_with("101", "2")
    assert rewards.add_vip.await_args_list == [call("101", "2"), call("101", "3")]
    history = (await pg_session.scalars(select(vip.VipHistory).order_by(vip.VipHistory.id))).all()
    assert history[0].revoked_at and history[1].revoked_at is None
    status = await vip.update_vip_settings(pg_session, {"steal_20_cost": 200})
    assert status["mode"] == "steal" and status["pool_active"] == 1
    assert not (await vip.set_vip_enabled(pg_session, False))["enabled"]


@pytest.mark.parametrize("fault,expected", [("none", "failed_chance"), ("timeout", "needs_review"),
                                            ("grant", "refunded"), ("refund", "retry_refund")])
async def test_vip_failed_steal(play, rewards, fault, expected):
    await play("2")
    if fault == "timeout":
        rewards.timeout.side_effect = TimeoutError()
    if fault in ("grant", "refund"):
        rewards.add_vip.side_effect = [vip.TwitchVipError("grant", 403), None]
        if fault == "refund":
            rewards.update_redemption.side_effect = vip.TwitchVipError("offline")
    roll = 21 if fault in ("none", "timeout") else 20
    assert (await play("3", "steal_20", roll)).status == expected
    if roll == 21:
        rewards.timeout.assert_awaited_once_with("101", "101", "3", 15)
        rewards.remove_vip.assert_not_awaited()
    else:
        assert rewards.add_vip.await_args_list[-2:] == [call("101", "3"), call("101", "2")]


async def test_vip_confirm_retry_does_not_grant_twice(pg_session, play, rewards):
    rewards.update_redemption.side_effect = [TimeoutError(), TimeoutError(), None]
    row = await play("2")
    settings = await pg_session.get(vip.VipStealSettings, row.settings_id)
    for expected in ("awaiting_fulfillment", "completed"):
        assert row.status == "awaiting_fulfillment"
        retry = await vip._claim_attempt(pg_session, settings.id)
        await vip._process_attempt(pg_session, settings, retry, rewards, "101")
        assert retry.status == expected
    rewards.add_vip.assert_awaited_once()
    assert await vip._claim_attempt(pg_session, settings.id) is None


@pytest.mark.parametrize("refund_fails", [True, False])
async def test_vip_failed_base_grant(play, rewards, refund_fails):
    rewards.add_vip.side_effect = vip.TwitchVipError("denied", 403)
    if refund_fails:
        rewards.update_redemption.side_effect = vip.TwitchVipError("down")
    assert (await play("2")).status == ("retry_refund" if refund_fails else "refunded")


FIRST = "603caa69fccf9c40e807ab87"
SECOND = "603caa69fccf9c40e807ab88"


@pytest.fixture
async def emotes(pg_session, rewards, monkeypatch):
    api = AsyncMock(spec=tv.SevenTvApi)
    api.get_emote.return_value = {"defaultName": "Smile"}
    api.get_set.return_value = {"emotes": {"items": []}}
    monkeypatch.setattr(tv, "SevenTvApi", Mock(return_value=api))
    await tv.update_seventv_settings(pg_session, {"pool_size": 1, "emote_set_id": "set"})
    assert (await tv.set_seventv_enabled(pg_session, True))["reward_configured"]
    settings = await pg_session.scalar(select(tv.SevenTvSettings))
    reward = await tv._sync_reward(pg_session, settings, rewards, "101")

    async def redeem(key, emote):
        rewards.list_unfulfilled.return_value = [{}, redemption(key, "2", f"https://7tv.app/emotes/{emote}")]
        args = pg_session, settings, reward, rewards, "101"
        assert await tv._ingest(*args) == 1
        assert await tv._ingest(*args) == 0
        row = await tv._claim(pg_session, settings.id)
        await tv._process(pg_session, settings, row, reward, rewards, api, "101")
        return row

    return api, redeem


@pytest.mark.parametrize("failure,status", [(0, "completed"), (1, "refunded"), (2, "queued")])
async def test_emote_eviction(pg_session, emotes, failure, status):
    api, redeem = emotes
    assert (await redeem("1", FIRST)).status == "completed"
    assert (await redeem("2", FIRST)).status == "refunded"
    api.add_emote.side_effect = [TimeoutError()] * failure + [None]
    assert (await redeem("3", SECOND)).status == status
    api.remove_emote.assert_awaited_once_with("set", FIRST, "Smile")
    if failure:
        assert api.add_emote.await_args == call("set", FIRST, "Smile")
    active = await pg_session.scalar(select(tv.SevenTvPoolEntry.emote_id).where(
        tv.SevenTvPoolEntry.removed_at.is_(None)))
    assert active == (FIRST if failure else SECOND)
    assert (await tv.update_seventv_settings(pg_session, {"reward_cost": 50}))["pool_active"] == 1
    assert not (await tv.set_seventv_enabled(pg_session, False))["enabled"]


async def test_emote_bad_input_and_remote_duplicate(emotes, rewards):
    api, redeem = emotes
    assert (await redeem("1", "bad")).status == "refunded"
    api.get_set.return_value = {"emotes": {"items": [{"emote": {"id": FIRST}}]}}
    assert (await redeem("2", FIRST)).status == "refunded"
    api.add_emote.assert_not_awaited()
    assert rewards.update_redemption.await_args.args[-1] == "CANCELED"


async def test_emote_confirmation_retries(pg_session, emotes, rewards):
    api, redeem = emotes
    rewards.update_redemption.side_effect = [TimeoutError(), TimeoutError(), None]
    row = await redeem("1", FIRST)
    assert row.status == "awaiting_fulfillment"
    await pg_session.commit()
    logger = Mock()
    for expected in ("awaiting_fulfillment", "completed"):
        await tv._tick(logger)
        logger.exception.assert_not_called()
        await pg_session.refresh(row)
        assert row.status == expected
        await pg_session.commit()
    api.add_emote.assert_awaited_once()


async def test_vip_worker_requeues_failed_refund(pg_session, rewards):
    logger = Mock()
    await vip._worker_tick(logger)
    rewards.list_rewards.assert_not_awaited()
    await vip.set_vip_enabled(pg_session, True)
    steal = vip.REWARD_SPECS[1].title
    rewards.list_unfulfilled.side_effect = lambda channel, key: (
        [redemption("steal", "9")] if key == steal else []
    )
    rewards.update_redemption.side_effect = vip.TwitchVipError("offline")
    await vip._worker_tick(logger)
    attempt = (await pg_session.scalars(select(vip.VipStealAttempt))).one()
    assert attempt.status == "retry_refund"
    assert "offline" in attempt.error_message
    await pg_session.commit()
    rewards.update_redemption.side_effect = None
    await vip._worker_tick(logger)
    await pg_session.refresh(attempt)
    assert attempt.status == "refunded"
    logger.exception.assert_not_called()


async def test_emote_worker_requeues_failed_refund(pg_session, emotes, rewards):
    api, redeem = emotes
    await redeem("old", FIRST)
    rewards.list_unfulfilled.return_value = [redemption("repeat", "9", f"https://7tv.app/emotes/{FIRST}")]
    rewards.update_redemption.side_effect = vip.TwitchVipError("offline")
    logger = Mock()
    await tv._tick(logger)
    row = await pg_session.scalar(select(tv.SevenTvRedemption).filter_by(twitch_redemption_id="repeat"))
    assert row.status == "queued"
    assert "offline" in row.error_message
    await pg_session.commit()
    rewards.update_redemption.side_effect = None
    await tv._tick(logger)
    await pg_session.refresh(row)
    assert row.status == "refunded"
    api.add_emote.assert_awaited_once()
    logger.exception.assert_not_called()


async def test_failed_reward_setup_rolls_back(pg_session, rewards):
    assert not (await vip.get_vip_status(pg_session))["enabled"]
    rewards.create_reward.return_value = {}
    rewards.create_reward.side_effect = None
    with pytest.raises(vip.TwitchVipError):
        await vip.set_vip_enabled(pg_session, True)
    assert not (await vip.get_vip_status(pg_session))["enabled"]


async def test_emote_worker_requires_configuration(pg_session, rewards, monkeypatch):
    await tv._tick(Mock())
    rewards.list_rewards.assert_not_awaited()
    with pytest.raises(tv.SevenTvError, match="ID"):
        await tv.set_seventv_enabled(pg_session, True)
    monkeypatch.setattr(tv.app_settings, "SEVENTV_TOKEN", None)
    with pytest.raises(tv.SevenTvError, match="SEVENTV_TOKEN"):
        await tv.set_seventv_enabled(pg_session, True)
    assert not (await tv.get_seventv_status(pg_session))["enabled"]


async def test_timeout_confirmation_failure_never_repeats_penalty(pg_session, play, rewards):
    await play("2")
    rewards.update_redemption.reset_mock()
    rewards.update_redemption.side_effect = [TimeoutError(), None]
    task = await play("3", "steal_20", 95)
    assert task.status == "retry_timeout"
    settings = await pg_session.get(vip.VipStealSettings, task.settings_id)
    retry = await vip._claim_attempt(pg_session, task.settings_id)
    await vip._process_attempt(pg_session, settings, retry, rewards, "101")
    assert retry.status == "failed_chance"
    rewards.timeout.assert_awaited_once()
    assert [c.args[-1] for c in rewards.update_redemption.await_args_list] == ["FULFILLED"] * 2
