"""Provider concurrency with loopback HTTP and controlled blocking searches."""
import asyncio
import threading
from unittest.mock import AsyncMock, Mock

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from pipeline.ingest import igdb_api as igdb
from services import hltb_service as hltb, hltb_workers, igdb_service as auth


async def test_igdb_pool_reuses_socket_and_shares_queries(monkeypatch):
    connections = set()
    calls = []

    async def handle(request):
        connections.add(request.transport)
        calls.append(await request.text())
        return web.json_response([{"id": 7, "name": "Hades"}])

    app = web.Application()
    app.router.add_post("/games", handle)
    monkeypatch.setattr(igdb, "build_igdb_auth_headers", AsyncMock(return_value={}))
    async with TestServer(app, host="127.0.0.1") as server:
        monkeypatch.setattr(igdb, "IGDB_GAMES_URL", str(server.make_url("/games")))
        async with igdb.igdb_pool(requests_per_second=2):
            state = igdb._get_state()
            session = state.session
            results = await asyncio.gather(*(igdb.fetch_igdb_metadata_by_id(7) for _ in range(20)))
            assert all(meta.title == "Hades" for meta in results)
            assert len(calls) == 1
            await asyncio.gather(*(igdb.fetch_igdb_metadata_by_slug("hades") for _ in range(20)))
            assert len(calls) == 2 and len(connections) == 1
            assert session.connector.limit == 2
            assert state.rate._max_calls == 2
        assert session.closed and state.session is None


async def test_igdb_unauthorized_burst_rotates_once(monkeypatch):
    calls = []

    async def handle(request):
        assert not request.query
        calls.append(await request.post())
        return web.json_response({"access_token": "new", "expires_in": 3600})

    app = web.Application()
    app.router.add_post("/oauth", handle)
    monkeypatch.setattr(auth, "IGDB_CLIENT_ID", "fake")
    monkeypatch.setattr(auth, "IGDB_CLIENT_SECRET", "local")
    async with TestServer(app, host="127.0.0.1") as server:
        monkeypatch.setattr(auth, "TWITCH_TOKEN_URL", str(server.make_url("/oauth")))
        auth._get_state().token = "old"
        headers = await asyncio.gather(*(
            auth.build_igdb_auth_headers(force_refresh=True, rejected="Bearer old") for _ in range(20)
        ))
        assert all(h["Authorization"] == "Bearer new" for h in headers)
        assert len(calls) == 1


async def test_igdb_cancel_waiter_does_not_cancel_other_waiters(monkeypatch):
    started, release = asyncio.Event(), asyncio.Event()

    async def fetch(*args):
        started.set()
        await release.wait()
        return [{"id": 1, "name": "Hades"}]

    query = AsyncMock(side_effect=fetch)
    monkeypatch.setattr(igdb, "_igdb_query", query)
    tasks = [asyncio.create_task(igdb.fetch_recommendation_metadata(" Hades ")) for _ in range(20)]
    await asyncio.wait_for(started.wait(), 3)
    tasks[0].cancel()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await tasks[0]
    results = await asyncio.gather(*tasks[1:])
    assert all(result.title == "Hades" for result in results)
    assert await igdb.fetch_recommendation_metadata("hades") is results[0]
    query.assert_awaited_once()


async def test_igdb_error_is_not_cached_and_batches_are_complete(monkeypatch):
    query = AsyncMock(side_effect=[None, [{"id": 1, "name": "Hades"}], [{"id": 1}], [{"id": 501}]])
    monkeypatch.setattr(igdb, "_igdb_query", query)
    assert await igdb.fetch_igdb_metadata("Hades") is None
    assert (await igdb.fetch_igdb_metadata("Hades")).title == "Hades"
    ids = [str(i) for i in range(1, 502)] + ["2", "pending-6", None]
    assert await igdb.fetch_games_by_ids(ids) == [{"id": 1}, {"id": 501}]
    assert query.await_count == 4
    assert "where id = (501);" in query.await_args.args[-1]


async def test_hltb_identical_names_and_ids_share_only_overlapping_requests(monkeypatch):
    entry = object()
    search = Mock(return_value=entry)
    by_id = Mock(return_value=entry)
    monkeypatch.setattr(hltb, "_search_hltb", search)
    monkeypatch.setattr(hltb, "HowLongToBeat", lambda: Mock(search_from_id=by_id))
    results = await asyncio.gather(*(hltb._search_hltb_with_retries(name)
                                     for name in ["Hades", " hades  "] * 10))
    assert results == [(entry, True)] * 20
    search.assert_called_once()
    assert await asyncio.gather(*(hltb._fetch_hltb_entry_by_id(7) for _ in range(20))) == [entry] * 20
    by_id.assert_called_once_with(7)
    assert await hltb._fetch_hltb_entry_by_id(7) is entry
    assert by_id.call_count == 2


async def test_hltb_timeout_does_not_release_a_running_thread(monkeypatch):
    gate = threading.Event()
    started = []
    loop = asyncio.get_running_loop()

    def search(query):
        started.append(query)
        gate.wait(5)
        return query

    monkeypatch.setattr(hltb, "_search_hltb", search)
    monkeypatch.setattr(hltb, "HLTB_REQUEST_TIMEOUT_SECONDS", 0.15)
    upgrade = AsyncMock()
    monkeypatch.setattr(hltb, "_maybe_upgrade_hltb_lib", upgrade)
    try:
        calls = [hltb._search_hltb_with_retries(str(i)) for i in range(20)]
        assert await asyncio.gather(*calls) == [(None, False)] * 20
        assert len(started) == 2
        assert await hltb._search_hltb_with_retries(started[0]) == (None, False)
        assert len(started) == 2
        upgrade.assert_not_awaited()
    finally:
        gate.set()
        async with asyncio.timeout(3):
            while loop in hltb_workers._workers:
                await asyncio.sleep(0.01)
    assert await hltb._search_hltb_with_retries("next") == ("next", True)


async def test_hltb_runtime_upgrade_off(monkeypatch):
    install = Mock(side_effect=AssertionError("unexpected package install"))
    monkeypatch.setattr(hltb, "_run_pip_upgrade_hltb", install)
    monkeypatch.setattr(hltb, "HLTB_AUTO_UPGRADE", False)
    assert not await hltb._maybe_upgrade_hltb_lib()
    install.assert_not_called()


async def test_suggestion_capacity_shared_and_recovered(monkeypatch):
    from fastapi import HTTPException
    from backend.routers.recommendations import search_recommendations

    ready, release = asyncio.Event(), asyncio.Event()
    calls = 0

    async def lookup(*args):
        nonlocal calls
        calls += 1
        if calls == 4:
            ready.set()
        await release.wait()
        return [{"id": 7, "name": "Hades"}]

    monkeypatch.setattr(igdb, "_igdb_query", lookup)
    pending = [asyncio.create_task(igdb.search_recommendation_candidates(q))
               for q in ["Hades", "Portal", "Control", "Doom", "  hades"]]
    try:
        await asyncio.wait_for(ready.wait(), 2)
        with pytest.raises(HTTPException) as error:
            await search_recommendations("Another")
        assert error.value.status_code == 429
    finally:
        release.set()
        await asyncio.gather(*pending)
    assert (await igdb.search_recommendation_candidates("HADES"))[0].title == "Hades"
    assert calls == 4
    await igdb.search_recommendation_candidates("Another")
    assert calls == 5


async def test_suggestion_outage_is_distinct_from_no_matches(monkeypatch):
    from fastapi import HTTPException
    from backend.routers.recommendations import search_recommendations

    query = AsyncMock(side_effect=[None, []])
    monkeypatch.setattr(igdb, "_igdb_query", query)
    with pytest.raises(HTTPException) as error:
        await search_recommendations("Portal")
    assert error.value.status_code == 503
    assert (await search_recommendations("Portal")).candidates == []
    assert (await search_recommendations("Portal")).candidates == []
    assert query.await_count == 2
