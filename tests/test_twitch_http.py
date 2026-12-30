"""Only loopback HTTP, with synthetic OAuth and Helix responses."""
import asyncio
from collections import Counter
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from services import chat_sender, shared_requests, twitch_http, twitch_service as twitch


@pytest.fixture
async def helix(monkeypatch):
    state = SimpleNamespace(calls=Counter(), connections=set(), fail=False, active=0, peak=0,
                            started=asyncio.Event(), release=asyncio.Event(), auth=[], cookies=[])
    state.release.set()

    async def handle(request):
        path = request.path
        state.calls[path] += 1
        state.connections.add(request.transport)
        state.cookies.append(request.cookies)
        state.auth.append(request.headers.get("Authorization"))
        state.active += 1
        state.peak = max(state.active, state.peak)
        state.started.set()
        try:
            await state.release.wait()
            if path == "/token":
                assert not request.query
                assert (await request.post())["client_secret"] == "fake-secret"
                if state.fail:
                    return web.json_response({"error": "secret-response"}, status=503)
                response = web.json_response({"access_token": "synthetic", "expires_in": 3600})
                response.set_cookie("test", "not-for-other-requests")
                return response
            if state.fail:
                return web.json_response({"error": "revoked"}, status=401)
            if path == "/users":
                return web.json_response({"data": [{"id": request.query["login"]}]})
            if path == "/messages":
                return web.json_response({"data": [{"is_sent": True, "message_id": "ok"}]})
            if path == "/streams":
                return web.json_response({"data": [{"game_name": "test"}]})
            return web.json_response({"data": [{"id": request.query["id"], "name": "test"}]})
        finally:
            state.active -= 1

    app = web.Application()
    app.router.add_route("*", "/{path}", handle)
    async with TestServer(app, host="127.0.0.1") as server:
        for module, urls in (
            (twitch, {"TOKEN_URL": "/token", "GAMES_URL": "/games", "STREAMS_URL": "/streams"}),
            (chat_sender, {"USERS_URL": "/users", "CHAT_MESSAGES_URL": "/messages"}),
        ):
            for name, path in urls.items():
                monkeypatch.setattr(module, name, str(server.make_url(path)))
        monkeypatch.setattr(twitch, "CLIENT_ID", "client")
        monkeypatch.setattr(twitch, "CLIENT_SECRET", "fake-secret")
        monkeypatch.setattr(twitch, "TWITCH_PRIMARY_CHANNEL", "channel")
        monkeypatch.setattr(twitch, "_app_token_cache", {})
        monkeypatch.setattr(twitch, "_game_cache", {})
        monkeypatch.setattr(chat_sender.settings, "TWITCH_NICK", "bot")
        monkeypatch.setattr(chat_sender.settings, "CLIENT_ID", "client")
        monkeypatch.setattr(chat_sender, "_id_cache", {})
        try:
            yield state
        finally:
            state.release.set()


async def test_token_failure_shared_then_recovered(helix):
    helix.fail = True
    async with twitch_http.pool():
        errors = await asyncio.gather(*(twitch.get_app_access_token() for _ in range(20)),
                                      return_exceptions=True)
        assert all(isinstance(e, RuntimeError) and "503" in str(e) and "secret" not in str(e)
                   for e in errors)
        assert helix.calls["/token"] == 1
        helix.fail = False
        assert await asyncio.gather(*(twitch.get_app_access_token() for _ in range(20))) == ["synthetic"] * 20
        assert await twitch.get_app_access_token() == "synthetic"
        assert helix.calls["/token"] == 2
        twitch._app_token_cache["expires_at"] = 0
        assert await twitch.get_app_access_token() == "synthetic"
        assert helix.calls["/token"] == 3


async def test_connections_reused_without_sharing_credentials_or_chat_writes(helix):
    async with twitch_http.pool(), twitch_http.client() as session:
        assert session.timeout.total == 10
        async with twitch_http.pool(), twitch_http.client() as other:
            assert other is session
        assert not session.closed
        assert await asyncio.gather(*(twitch.get_current_game() for _ in range(20))) == ["test"] * 20
        await asyncio.gather(*(twitch.get_game_by_category_id("1") for _ in range(20)))
        await asyncio.gather(*(chat_sender.resolve_user_id("Bot") for _ in range(20)))
        assert len(helix.connections) == 1
        assert helix.auth == [None] + ["Bearer synthetic"] * 3
        assert not any(helix.cookies)
        assert await asyncio.gather(*(chat_sender.send_message("channel", "hello") for _ in range(3))) == ["ok"] * 3
        assert helix.calls == {"/token": 1, "/streams": 1, "/games": 1, "/users": 2, "/messages": 3}
    assert session.closed
    async with twitch_http.client() as standalone:
        assert standalone is not session
    assert standalone.closed


async def test_rejected_token_is_invalidated_without_replaying_chat(helix):
    async with twitch_http.pool():
        await chat_sender.resolve_user_id("bot")
        await chat_sender.resolve_user_id("channel")
        helix.fail = True
        assert await chat_sender.send_message("channel", "once") is None
        assert helix.calls["/messages"] == 1
        assert not twitch._app_token_cache
        helix.fail = False
        assert await twitch.get_current_game() == "test"
        twitch.invalidate_app_token("old")
        assert await twitch.get_app_access_token() == "synthetic"
        assert helix.calls["/token"] == 2


async def test_limit_parallel_connections_and_isolate_categories(helix):
    async with twitch_http.pool():
        await twitch.get_app_access_token()
        helix.release.clear()
        tasks = [asyncio.create_task(twitch.get_game_by_category_id(i)) for i in range(1, 21)]
        try:
            async with asyncio.timeout(4):
                while helix.active < 8:
                    await asyncio.sleep(0.01)
            assert helix.peak == 8
        finally:
            helix.release.set()
            results = await asyncio.gather(*tasks)
        assert [r["id"] for r in results] == list(map(str, range(1, 21)))
        assert helix.peak == 8


async def test_cancel_one_waiter_or_last_waiter(helix):
    async with twitch_http.pool():
        helix.release.clear()
        one, two = [asyncio.create_task(twitch.get_app_access_token()) for _ in range(2)]
        await asyncio.wait_for(helix.started.wait(), 3)
        one.cancel()
        with pytest.raises(asyncio.CancelledError):
            await one
        helix.release.set()
        assert await two == "synthetic"
        assert helix.calls["/token"] == 1
        helix.release.clear()
        helix.started.clear()
        last = asyncio.create_task(twitch.get_current_game())
        await asyncio.wait_for(helix.started.wait(), 3)
        last.cancel()
        with pytest.raises(asyncio.CancelledError):
            await last
        assert not shared_requests._pending
        helix.release.set()
        assert await twitch.get_current_game() == "test"


def test_pool_is_bound_to_one_loop():
    async def run():
        async with twitch_http.pool(), twitch_http.client() as session:
            return session

    first = asyncio.run(run())
    second = asyncio.run(run())
    assert first.closed and second.closed and first is not second


async def test_bot_start_failure_closes_pool(monkeypatch):
    from core.bot import Bot, commands

    observed = []

    async def start(*args, **kwargs):
        async with twitch_http.client() as session:
            observed.append(session)
        assert not session.closed
        raise RuntimeError("startup failed")

    monkeypatch.setattr(commands.Bot, "start", start)
    with pytest.raises(RuntimeError, match="startup failed"):
        await Bot.start(object.__new__(Bot))
    assert observed[0].closed


async def test_api_lifespan_closes_pool(monkeypatch):
    from contextlib import nullcontext
    from backend import app

    monkeypatch.setattr(app, "AsyncSessionLocal", lambda: nullcontext(None))
    for name in ("ensure_default_social_icons", "cleanup_expired_sessions_loop", "sync_twitch_bans_loop", "history_loop"):
        monkeypatch.setattr(app, name, AsyncMock())
    api = app.create_app()
    async with api.router.lifespan_context(api):
        async with twitch_http.client() as session:
            assert not session.closed
        assert not session.closed
    assert session.closed
