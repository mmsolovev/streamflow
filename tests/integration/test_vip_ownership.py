from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy import select

from database.models import VipOwnership
from services import lotto_vip as lotto, vip_steal_service as pool
from services.lotto_service import LottoConflict
from services.vip_ownership import Owner, VipAccount
from utils.time_utils import utc_now_naive
from .test_lotto_vip import winner
from .test_rewards import play, redemption, rewards  # noqa: F401


@pytest.fixture
async def pg_session(pg_sessions):
    async with pg_sessions() as db:
        yield db


@pytest.fixture(autouse=True)
def local(monkeypatch, rewards):
    monkeypatch.setattr(lotto, "_client", AsyncMock(return_value=(rewards, "101")))


async def test_pool_blocks_prize_before_and_after_twitch(pg_sessions, pg_session, play, rewards):
    ticket = await winner(pg_session, "2")

    async def check(*args):
        async with pg_sessions() as other:
            with pytest.raises(LottoConflict):
                await lotto.grant(other, ticket.id, 3)
        return False

    rewards.is_vip.side_effect = check
    assert (await play("2")).status == "completed"
    with pytest.raises(LottoConflict):
        await lotto.grant(pg_session, ticket.id, 3)
    await pg_session.refresh(ticket)
    assert ticket.vip_status is None and ticket.vip_until is None
    rewards.add_vip.assert_awaited_once()


async def test_prize_blocks_purchase_during_grant(pg_sessions, play):
    async with pg_sessions() as other:
        ticket = await winner(other, "2")
        api = AsyncMock()

        async def check(*args):
            assert (await play("2")).status == "refunded"
            return False

        api.is_vip.side_effect = check
        await lotto.grant(other, ticket.id, 3, client_factory=AsyncMock(return_value=(api, "101")))
        assert await VipAccount("101", "2").owned_by(other, Owner("lotto", ticket.id))


@pytest.mark.parametrize("origin", ["manual", "lotto", "future"])
async def test_existing_vip_never_rolls_or_pays(pg_session, play, rewards, origin, monkeypatch):
    await play("2")
    if origin == "lotto":
        ticket = await winner(pg_session, "3")
        await lotto.grant(pg_session, ticket.id, 3)
    elif origin == "future":
        assert await VipAccount("101", "3").reserve(pg_session, Owner("promo", "spring"))
    else:
        await rewards.add_vip("101", "3")
    rewards.reset_mock()
    roll = Mock(side_effect=AssertionError("unexpected roll"))
    monkeypatch.setattr(pool, "random", Mock(randint=roll))
    for key in ("base", "steal_20"):
        assert (await play("3", key, None)).status == "refunded"
        assert rewards.update_redemption.await_args.args[-1] == "CANCELED"
    rewards.timeout.assert_not_awaited()
    rewards.add_vip.assert_not_awaited()
    rewards.remove_vip.assert_not_awaited()
    roll.assert_not_called()


async def test_wrong_owner_blocks_both_removers(pg_session, play, rewards):
    ticket = await winner(pg_session, "3")
    await lotto.grant(pg_session, ticket.id, 3)
    entry = (await play("2")).pool_entry_id
    promo = Owner("promo", "spring")
    for user, owner in [("2", Owner("pool", entry)), ("3", Owner("lotto", ticket.id))]:
        account = VipAccount("101", user)
        assert await account.transfer(pg_session, owner, promo)
        assert not await account.release(pg_session, owner)
        assert await VipAccount("102", user).reserve(pg_session, owner)
    ticket.vip_next_at = ticket.vip_until = utc_now_naive()
    await pg_session.commit()
    await lotto.expire(pg_session, ticket.id)
    assert ticket.vip_status == "review"
    assert (await play("4", "steal_20")).status == "refunded"
    with pytest.raises(LottoConflict):
        await lotto.decide(pg_session, ticket.id, ticket.vip_revision, "confirm")
    rewards.remove_vip.assert_not_awaited()


@pytest.mark.parametrize("restore", [True, False])
async def test_uncertain_swap_quarantines_both_accounts(pg_session, play, rewards, restore):
    await play("2")
    rewards.add_vip.side_effect = [pool.TwitchVipError("denied", 403), TimeoutError()] if restore else TimeoutError()
    attempt = await play("3", "steal_20")
    assert attempt.status == "needs_review"
    assert await VipAccount("101", "3").owned_by(pg_session, Owner("pool_attempt", attempt.id))
    assert await VipAccount("101", "2").owned_by(pg_session, Owner("pool_swap", attempt.id))
    assert (await play("4", "steal_20")).status == "refunded"
    rewards.remove_vip.assert_awaited_once()


async def test_retry_only_cancels_even_when_role_disappears(pg_session, rewards, play):
    await rewards.add_vip("101", "3")
    rewards.update_redemption.side_effect = [TimeoutError(), None]
    task = await play("3")
    assert task.status == "retry_refund"
    await rewards.remove_vip("101", "3")
    settings = await pg_session.get(pool.VipStealSettings, task.settings_id)
    retry = await pool._claim_attempt(pg_session, settings.id)
    await pool._process_attempt(pg_session, settings, retry, rewards, "101")
    assert retry.status == "refunded"
    rewards.add_vip.assert_awaited_once()
    assert await pg_session.scalar(select(VipOwnership)) is None


async def test_future_source_requires_matching_committed_reference(pg_session, rewards):
    account = VipAccount("101", "5")
    owner, stale = Owner("promo", "new"), Owner("promo", "old")
    assert await account.reserve(pg_session, owner)
    await pg_session.commit()
    for action in (account.grant, account.revoke):
        with pytest.raises(RuntimeError, match="VIP reservation lost"):
            await action(pg_session, stale, rewards)
    rewards.add_vip.assert_not_awaited()
    rewards.remove_vip.assert_not_awaited()
    await account.grant(pg_session, owner, rewards)
    await account.revoke(pg_session, owner, rewards)
    assert await account.release(pg_session, owner)


async def test_expired_prize_can_join_pool(pg_session, play, rewards):
    ticket = await winner(pg_session, "3")
    await lotto.grant(pg_session, ticket.id, 3)
    ticket.vip_next_at = ticket.vip_until = utc_now_naive()
    await pg_session.commit()
    await lotto.expire(pg_session, ticket.id)
    assert ticket.vip_status == "expired"
    entry = (await play("3")).pool_entry_id
    assert await VipAccount("101", "3").owned_by(pg_session, Owner("pool", entry))
    await lotto.expire(pg_session, ticket.id)
    rewards.remove_vip.assert_awaited_once()


async def test_missing_pool_role_is_retired_before_roll(pg_session, play, rewards):
    entry = (await play("2")).pool_entry_id
    await rewards.remove_vip("101", "2")
    assert (await play("3", "steal_20", 100)).status == "refunded"
    assert (await pg_session.get(pool.VipStealPoolEntry, entry)).revoke_reason == "missing"
    rewards.timeout.assert_not_awaited()
    assert (await play("4")).status == "completed"


async def test_read_failure_releases_reservations(pg_session, play, rewards):
    entry = (await play("2")).pool_entry_id
    rewards.is_vip.side_effect = TimeoutError()
    assert (await play("3", "steal_20")).status == "refunded"
    assert await VipAccount("101", "2").owned_by(pg_session, Owner("pool", entry))
    assert not await pg_session.get(VipOwnership, ("101", "3"))
    rewards.remove_vip.assert_not_awaited()
    rewards.timeout.assert_not_awaited()


async def test_last_slot_reserved_during_remote_request(pg_session, pg_sessions, play, rewards):
    async def delayed(*_):
        assert not pg_session.in_transaction()
        async with pg_sessions() as db:
            settings = await db.scalar(select(pool.VipStealSettings))
            reward = await db.scalar(select(pool.TwitchReward).where(
                pool.TwitchReward.title == pool.REWARD_SPECS[0].title))
            rewards.list_unfulfilled.return_value = [redemption("parallel", "4")]
            await pool._ingest_redemptions(db, settings, {"base": reward}, rewards, "101")
            attempt = await pool._claim_attempt(db, settings.id)
            await pool._process_attempt(db, settings, attempt, rewards, "101")
            assert attempt.status == "refunded"
            assert "заполнен" in attempt.error_message
        return False

    rewards.is_vip.side_effect = delayed
    assert (await play("2")).status == "completed"
    rewards.add_vip.assert_awaited_once_with("101", "2")


async def test_old_sandbox_profile_restores_prize(pg_session, tmp_path, monkeypatch):
    from sandbox.vip import CHANNEL, LocalVip
    monkeypatch.setenv("MEDIA_STORAGE_DIR", str(tmp_path / "media"))
    ticket = await winner(pg_session, "3")
    ticket.broadcaster_id = "sandbox"
    ticket.vip_status = "active"
    owner = Owner("lotto", ticket.id)
    await VipAccount("sandbox", "3").reserve(pg_session, owner)
    await pg_session.commit()
    api = LocalVip()
    await api.restore()
    assert await api.is_vip(CHANNEL, "3")
    await pg_session.refresh(ticket)
    assert ticket.broadcaster_id == CHANNEL
    assert await VipAccount(CHANNEL, "3").owned_by(pg_session, owner)
