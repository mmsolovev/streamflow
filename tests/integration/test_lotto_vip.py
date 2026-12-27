import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from database.models import LottoRound, LottoTicket
from services import lotto_vip as vip
from services.lotto_service import LottoConflict
from services.twitch.vip import TwitchVipError
from utils.time_utils import utc_now_naive


@pytest.fixture
def api(monkeypatch):
    client = AsyncMock()
    client.is_vip.return_value = False
    monkeypatch.setattr(vip, "_client", AsyncMock(return_value=(client, "99")))
    return client


async def winner(db, user="123"):
    now = utc_now_naive()
    game = LottoRound(status="finished", opened_at=now, finished_at=now, draws=[1, 2, 3, 4])
    db.add(game)
    await db.flush()
    ticket = LottoTicket(round_id=game.id, twitch_id=user, name="Winner", won=True,
                         numbers=list(range(1, 9)))
    db.add(ticket)
    await db.commit()
    return ticket


async def test_same_account_concurrent_grants_release_row_during_http(pg_sessions, api):
    async with pg_sessions() as db:
        first, second = await winner(db), await winner(db)

        async def check(*_):
            assert not db.in_transaction()
            async with pg_sessions() as other:
                await other.scalar(select(LottoTicket).where(
                    LottoTicket.id == first.id).with_for_update(nowait=True))
                with pytest.raises(LottoConflict):
                    await vip.grant(other, second.id, 2)
            return False

        api.is_vip.side_effect = check
        await vip.grant(db, first.id, 7)
        api.add_vip.assert_awaited_once()
        await db.refresh(first)
        assert first.vip_status == "active"


async def test_uncertain_grant_requires_host_and_rejects_stale_decision(pg_sessions, api, monkeypatch):
    async with pg_sessions() as db:
        ticket = await winner(db)
        api.add_vip.side_effect = TimeoutError
        with pytest.raises(TimeoutError):
            await vip.grant(db, ticket.id, 1)
        await db.refresh(ticket)
        assert ticket.vip_status == "review" and ticket.vip_next_at is None
        until, revision = ticket.vip_until, ticket.vip_revision
        monkeypatch.setattr(vip, "utc_now_naive", lambda: until + timedelta(hours=1))
        api.is_vip.return_value = True
        await vip.process_due()
        api.remove_vip.assert_not_awaited()
        await vip.decide(db, ticket.id, revision, "confirm")
        with pytest.raises(LottoConflict):
            await vip.decide(db, ticket.id, revision, "manual")
        await db.rollback()
        await vip.process_due()
        await db.refresh(ticket)
        assert ticket.vip_status == "expired" and ticket.vip_until == until
        api.remove_vip.assert_awaited_once_with("99", "123")


async def test_no_repeat_delete_on_timeout_or_second_worker(pg_sessions, api, monkeypatch):
    async with pg_sessions() as db:
        ticket = await winner(db)
        await vip.grant(db, ticket.id, 1)
        monkeypatch.setattr(vip, "utc_now_naive", lambda: utc_now_naive() + timedelta(days=2))
        api.is_vip.return_value = True

        async def remove(*_):
            assert not db.in_transaction()
            async with pg_sessions() as other:
                await vip.expire(other, ticket.id)
            raise TimeoutError

        api.remove_vip.side_effect = remove
        with pytest.raises(TimeoutError):
            await vip.expire(db, ticket.id)
        await db.refresh(ticket)
        assert ticket.vip_status == "review"
        await vip.decide(db, ticket.id, ticket.vip_revision, "manual")
        await vip.process_due()
        await db.refresh(ticket)
        assert ticket.vip_status == "manual" and ticket.vip_next_at is None
        api.remove_vip.assert_awaited_once()


async def test_manual_override_while_worker_checks_twitch(pg_sessions, api, monkeypatch):
    async with pg_sessions() as db:
        ticket = await winner(db)
        await vip.grant(db, ticket.id, 1)
        monkeypatch.setattr(vip, "utc_now_naive", lambda: utc_now_naive() + timedelta(days=2))

        async def override(*_):
            assert not db.in_transaction()
            async with pg_sessions() as other:
                row = await other.get(LottoTicket, ticket.id)
                await vip.decide(other, row.id, row.vip_revision, "manual")
            return True

        api.is_vip.side_effect = override
        with pytest.raises(LottoConflict):
            await vip.expire(db, ticket.id)
        api.remove_vip.assert_not_awaited()


async def test_interrupted_request_and_read_backoff(pg_sessions, api, monkeypatch):
    async with pg_sessions() as db:
        ticket = await winner(db)
        api.add_vip.side_effect = TwitchVipError("denied", 403)
        with pytest.raises(TwitchVipError):
            await vip.grant(db, ticket.id, 1)
        api.add_vip.side_effect = asyncio.CancelledError
        with pytest.raises(asyncio.CancelledError):
            await vip.grant(db, ticket.id, 1)
        now = utc_now_naive() + timedelta(days=2)
        monkeypatch.setattr(vip, "utc_now_naive", lambda: now)
        await vip.process_due()
        await db.refresh(ticket)
        assert ticket.vip_status == "review"
        await vip.decide(db, ticket.id, ticket.vip_revision, "confirm")
        api.is_vip.side_effect = TimeoutError
        await vip.process_due()
        await vip.process_due()
        await db.refresh(ticket)
        assert ticket.vip_failures == 1 and ticket.vip_next_at == now + timedelta(minutes=1)
        api.remove_vip.assert_not_awaited()


async def test_late_success_cannot_undo_manual_decision(pg_sessions, api, monkeypatch):
    async with pg_sessions() as db:
        ticket = await winner(db)

        async def late_response(*_):
            assert not db.in_transaction()
            monkeypatch.setattr(vip, "utc_now_naive", lambda: utc_now_naive() + timedelta(minutes=3))
            await vip.process_due()
            async with pg_sessions() as other:
                row = await other.get(LottoTicket, ticket.id)
                assert row.vip_status == "review"
                await vip.decide(other, row.id, row.vip_revision, "manual")

        api.add_vip.side_effect = late_response
        with pytest.raises(LottoConflict):
            await vip.grant(db, ticket.id, 1)
        await db.refresh(ticket)
        assert ticket.vip_status == "manual"
        api.remove_vip.assert_not_awaited()


async def test_batch_limit_and_wrong_channel(pg_sessions, api, monkeypatch):
    async with pg_sessions() as db:
        first, second = await winner(db, "1"), await winner(db, "2")
        for ticket in (first, second):
            await vip.grant(db, ticket.id, 1)
        monkeypatch.setattr(vip, "BATCH_SIZE", 1)
        monkeypatch.setattr(vip, "utc_now_naive", lambda: utc_now_naive() + timedelta(days=2))
        vip._client.return_value = (api, "100")
        await vip.process_due()
        await db.refresh(first)
        await db.refresh(second)
        assert (first.vip_status, second.vip_status) == ("review", "active")
        vip._client.return_value = (api, "99")
        await vip.process_due()
        await db.refresh(second)
        assert second.vip_status == "expired"
        api.remove_vip.assert_not_awaited()
