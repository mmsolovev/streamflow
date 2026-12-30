import asyncio
from datetime import datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from backend.repositories.seventv import search_history
from database.models import SevenTvSync
from services.seventv_history import sync_history


def event(id, alias=None, emote="cat", group="winter"):
    return dict(id=id, emote_id=emote, set_id=group, kind="remove" if alias is None else "rename",
                alias=alias, old_alias="Old_Name" if alias else None, created_at=datetime(2025, 1, 1))


async def due(sessions):
    async with sessions.begin() as db:
        state = await db.get(SevenTvSync, "channel")
        state.next_attempt -= timedelta(days=1)


async def test_archive_search_and_recovery(pg_sessions):
    client = AsyncMock()
    first = dict(items=[event("2"), event("3", "Other", "dog", "summer")], has_more=True)
    last = dict(items=[event("1", "Cat"), event("2")], has_more=False)
    client.history.side_effect = [first, TimeoutError()]
    with pytest.raises(TimeoutError):
        await sync_history("channel", client, pause=0)
    async with pg_sessions() as db:
        partial = await search_history(db, "channel", "", None, 1)
        assert partial["failed"] and partial["synced_at"] is None and partial["total"] == 2
    await due(pg_sessions)
    client.history.side_effect = [first, dict(items=[], has_more=True), last]
    await asyncio.gather(*(sync_history("channel", client, pause=0) for _ in range(2)))
    assert client.history.call_count == 5
    async with pg_sessions() as db:
        found = await search_history(db, "channel", "oLD_n", "winter", 1)
        assert [item.id for item in found["items"]] == ["2", "1"]
        assert found["synced_at"] and not found["failed"]
        assert not (await search_history(db, "channel", "%", None, 1))["items"]
        assert not (await search_history(db, "other", "", None, 1))["items"]
    await due(pg_sessions)
    client.history.side_effect = [first]
    await sync_history("channel", client, pause=0)
    assert client.history.call_count == 6
    await due(pg_sessions)
    client.history.side_effect = [dict(items=[event("4", "new")], has_more=False)]
    await sync_history("channel", client, pause=0)
    async with pg_sessions() as db:
        assert (await search_history(db, "channel", "", None, 1))["total"] == 4


async def test_full_feed_stops_at_page_ten(pg_sessions):
    client = AsyncMock()
    client.history.side_effect = [
        dict(items=[event(f"{i:04}", "First" if i == 0 else None) for i in range(n, n + 100)],
             has_more=True) for n in reversed(range(0, 1000, 100))
    ]
    await sync_history("channel", client, pause=0)
    assert client.history.call_count == 10
    async with pg_sessions() as db:
        found = await search_history(db, "channel", "FIRST", None, 1)
        assert found["total"] == 1000 and found["has_more"] and len(found["items"]) == 50
        last = await search_history(db, "channel", "FIRST", None, 20)
        assert not last["has_more"] and last["items"][-1].id == "0000"
