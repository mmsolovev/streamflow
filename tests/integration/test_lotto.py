import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest

from backend.repositories.lotto import state
from services import lotto_service as lotto, lotto_vip
from utils.time_utils import utc_now_naive


async def test_registration_tie_history_and_vip(pg_sessions, monkeypatch):
    async with pg_sessions() as db:
        await lotto.register(db, "1", "Early")
        assert (await state(db)).status == "idle"
        await lotto.advance(db, "open", None, 0)
        rid = (await state(db)).round_id
        with pytest.raises(lotto.LottoConflict):
            await lotto.advance(db, "start", rid, 0)
        monkeypatch.setattr(lotto.rng, "sample", lambda pool, size: list(range(1, size+1)))
        await lotto.register(db, "1", "First")
        await lotto.register(db, "1", "Duplicate")
        await lotto.register(db, "2", "Second")
        await lotto.advance(db, "start", rid, 0)
        await lotto.register(db, "3", "Late")
        assert [t.name for t in (await state(db)).tickets] == ["First", "Second"]
        monkeypatch.setattr(lotto.rng, "choice", lambda pool: pool[0])
        for i in range(3):
            assert not await lotto.advance(db, "draw", rid, i)
        assert await lotto.advance(db, "draw", rid, 3) == ["First"]
        result = await state(db)
        assert result.draws == [1, 2, 3, 4]
        assert result.tickets[0].winning_cells == [0, 1, 2, 3]
        assert not result.tickets[1].won
        assert len(result.history) == 1
        await lotto.advance(db, "open", rid, 4)
        prize = (await state(db)).history[0]
        api = AsyncMock()
        monkeypatch.setattr(lotto_vip, "_client", AsyncMock(return_value=(api, "99")))
        api.is_vip.return_value = True
        with pytest.raises(lotto.LottoConflict):
            await lotto_vip.grant(db, prize.id, 7)
        api.add_vip.assert_not_awaited()
        api.is_vip.return_value = False
        await lotto_vip.grant(db, prize.id, 7)
        api.add_vip.assert_awaited_once_with("99", "1")
        await lotto_vip.expire(db, prize.id)
        api.remove_vip.assert_not_awaited()
        api.is_vip.return_value = True
        monkeypatch.setattr(lotto_vip, "utc_now_naive", lambda: utc_now_naive()+timedelta(days=8))
        await lotto_vip.expire(db, prize.id)
        await lotto_vip.expire(db, prize.id)
        api.remove_vip.assert_awaited_once_with("99", "1")
        assert (await state(db)).history[0].vip_status == "expired"


async def test_simultaneous_clicks(pg_sessions):
    async with pg_sessions() as db:
        await lotto.advance(db, "open", None, 0)
        await lotto.register(db, "1", "First")
        rid = (await state(db)).round_id
        await lotto.advance(db, "start", rid, 0)

    async def draw():
        async with pg_sessions() as db:
            return await lotto.advance(db, "draw", rid, 0)

    results = await asyncio.gather(draw(), draw(), return_exceptions=True)
    assert sum(isinstance(result, lotto.LottoConflict) for result in results) == 1
    async with pg_sessions() as db:
        game = await state(db)
        assert len(game.draws) == 1
        numbers = game.tickets[0].numbers
        assert len(set(numbers)) == 8 and min(numbers) >= 1 and max(numbers) <= 99
        await lotto.advance(db, "cancel", rid, 1)
        assert (await state(db)).status == "cancelled"
