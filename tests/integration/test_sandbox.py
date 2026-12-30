import httpx
import pytest
from sqlalchemy import text

from backend.app import create_app
from backend.config import get_backend_settings
from sandbox import seed, worker
from services import twitch_ban_service


async def setup_profile(pg_sessions, monkeypatch, profile):
    url = pg_sessions.kw["bind"].url
    assert url.database.startswith("case_")
    # The disposable template can inherit advanced sequences after rolled-back tests.
    # Reproduce initdb + migrations without touching the original template.
    async with pg_sessions.begin() as db:
        for table in ("users", "games", "streams"):
            assert not await db.scalar(text(f"SELECT EXISTS (SELECT 1 FROM {table})"))
            await db.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}','id'), 1, false)"))
    await seed.populate(url.render_as_string(hide_password=False), worker.ACTORS, profile)
    monkeypatch.setenv("SANDBOX_KEY", "unit-test")
    monkeypatch.setenv("SANDBOX_PROFILE", profile)
    settings = get_backend_settings()
    monkeypatch.setattr(settings, "backend_cookie_name", "sf_sandbox_session")
    monkeypatch.setattr(settings, "backend_csrf_cookie_name", "sf_sandbox_csrf")
    monkeypatch.setattr(settings, "backend_streamer_id", 2)
    monkeypatch.setattr(twitch_ban_service, "needs_ban_check", lambda _: False)


@pytest.mark.parametrize("profile, games", [("empty", 0), ("demo", 150)])
async def test_local_sessions_and_catalog(pg_sessions, monkeypatch, profile, games):
    await setup_profile(pg_sessions, monkeypatch, profile)
    from sandbox.seventv import populate_history
    await populate_history()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()), base_url=worker.ORIGIN) as prod:
        assert (await prod.post("/api/sandbox/lotto/fill")).status_code == 404
        assert (await prod.get("/api/sandbox/dashboard")).status_code == 404
        assert (await prod.post("/api/sandbox/dashboard")).status_code == 404
        assert (await prod.get("/api/sandbox/sources")).status_code == 404
        assert (await prod.post("/api/sandbox/sources/import")).status_code == 404
        assert (await prod.get("/api/sandbox/telegram")).status_code == 404
        assert (await prod.post("/api/sandbox/telegram")).status_code == 404
        assert (await prod.get("/api/sandbox/stream")).status_code == 404
        assert (await prod.post("/api/sandbox/stream")).status_code == 404
        assert (await prod.get("/api/sandbox/chat")).status_code == 404
        assert (await prod.post("/api/sandbox/chat")).status_code == 404
        assert (await prod.get("/api/sandbox")).status_code == 404
        assert (await prod.post("/api/sandbox/session/1")).status_code == 404

    transport = httpx.ASGITransport(app=worker.make_app())
    async with httpx.AsyncClient(transport=transport, base_url=worker.ORIGIN) as client:
        assert (await client.get("/api/sandbox")).status_code == 403
        client.headers.update({"x-sandbox-key": "unit-test", "origin": worker.ORIGIN})
        styles = (await client.get("/api/v1/users/styles?keys=sandboxowner&keys=i:990000001")).json()
        assert styles["sandboxowner"]["paint"]["background"].startswith("linear-gradient(")
        assert styles["sandboxowner"] == styles["i:990000001"]
        path = "/api/sandbox/session/"
        assert (await client.post(path + "1")).status_code == 403
        state = (await client.get("/api/sandbox")).json()
        nonce = {"X-CSRF-Token": state["csrf"]}
        assert (await client.post(path + "1", headers={**nonce, "origin": "https://other.invalid"})).status_code == 403
        assert (await client.post(path + "7", headers=nonce)).status_code == 404
        assert (await client.get("/api/v1/games")).json()["total"] == games
        for i, role in enumerate(("owner", "streamer", "admin", "editor", "user", "user"), 1):
            assert (await client.post(path + str(i), headers=nonce)).status_code == 200
            me = (await client.get("/api/v1/auth/me")).json()
            assert me["role"] == role
            assert me["is_service_banned"] == (i == 6)
            catalog = await client.get("/api/v1/7tv/set")
            assert catalog.status_code == (200 if i <= 3 else 403)
            choices = await client.get("/api/v1/7tv/sets")
            assert choices.status_code == catalog.status_code
            usage = await client.get("/api/v1/7tv/popularity?days=1")
            assert usage.status_code == catalog.status_code
            history = await client.get("/api/v1/7tv/history")
            assert history.status_code == catalog.status_code
            if i == 1:
                from sandbox.seventv import DemoCatalog, WINTER
                happy, pog, kekw, cat, _, heart = [item["id"] for item in DemoCatalog.active[:6]]
                assert usage.json()["counts"] == ({pog: 2, kekw: 1} if games else {})
                assert (await client.get("/api/v1/7tv/popularity?days=31")).status_code == 422
                async with pg_sessions.begin() as db:
                    await db.execute(text("""
                        INSERT INTO chat_messages(user_id,streamer_id,message,created_at,is_command,deleted_at)
                        VALUES (1,2,'Pog! pog xPog Heart  Heart',(now() AT TIME ZONE 'UTC') - interval '1 minute',false,null),
                               (1,2,'Pog',(now() AT TIME ZONE 'UTC') - interval '1 minute',true,null),
                               (1,2,'Pog',(now() AT TIME ZONE 'UTC') - interval '1 minute',false,(now() AT TIME ZONE 'UTC') - interval '1 minute'),
                               (1,1,'Pog',(now() AT TIME ZONE 'UTC') - interval '1 minute',false,null)
                    """))
                weekly = await client.get("/api/v1/7tv/popularity?days=7")
                assert weekly.json()["counts"] == ({heart: 2, pog: 2, kekw: 3} if games else {heart: 2})
            if i == 1:
                assert history.json()["items"][0]["old_alias"] == "HappyCat"
                async with pg_sessions.begin() as db:
                    await db.execute(text("""
                        INSERT INTO chat_messages(user_id,streamer_id,message,created_at)
                        VALUES (1,2,'Snow Pog KEKW KEKW PeepoHappy','2020-01-01 21:00'),
                               (1,2,'KEKW Snow','2020-02-01 00:00'),
                               (1,2,'PeepoHappy peepoHappy Pog','2020-02-28 20:59'),
                               (1,2,'Snow Pog','2020-02-28 21:00')
                    """))
                endpoint = "/api/v1/7tv/popularity"
                period = dict(start="2020-01-02T00:00:00+03:00", end="2020-02-29T00:00:00+03:00")
                assert (await client.get(endpoint, params=period)).json()["counts"] == {pog: 2, happy: 2, kekw: 1 + bool(games)}
                both = await client.get(endpoint, params=dict(period, set_id=WINTER))
                assert both.json()["counts"] == {
                    pog: 2, happy: 2, kekw: 1 + bool(games),
                    DemoCatalog.winter[2]["id"]: 4 if games else 2, DemoCatalog.winter[4]["id"]: 1,
                }
                async with pg_sessions.begin() as db:
                    await db.execute(text("""
                        INSERT INTO chat_messages(user_id,streamer_id,message,created_at)
                        VALUES (1,2,'HappyCat','2026-06-11 11:59'),
                               (1,2,'HappyCat HappyCat catJam','2026-06-11 12:00'),
                               (1,2,'HappyCat catJam','2026-06-12 12:00')
                    """))
                renamed = await client.get(endpoint, params=dict(
                    start="2026-06-11T11:59:00Z", end="2026-06-12T12:00:01Z",
                ))
                assert renamed.json()["counts"][cat] == (5 if games else 3)
                for invalid in ({}, dict(period, days=1), dict(start=period["start"]),
                                dict(period, end=period["start"]), dict(period, set_id="bad")):
                    assert (await client.get(endpoint, params=invalid)).status_code == 422
                assert catalog.json()["name"] == "Sandbox"
                assert choices.json()[1]["id"] == WINTER
                second = await client.get("/api/v1/7tv/set", params={"set_id": WINTER})
                assert second.json()["id"] == WINTER
                assert (await client.get("/api/v1/7tv/set?set_id=bad")).status_code == 422
                assert (await client.get("/api/v1/7tv/set?set_id=" + "9" * 24)).status_code == 404
                found = await client.get("/api/v1/7tv/search?tag=Christmas&query=cat")
                assert found.json()["items"][0]["alias"] == "catJamChristmas"
            if games:
                endpoint = "/api/v1/games/1/tags"
                assert (await client.patch(endpoint, json={})).status_code == 403
                csrf = client.cookies["sf_sandbox_csrf"]
                response = await client.patch(endpoint, json={"genres": ["Local"]}, headers={"X-CSRF-Token": csrf})
                assert response.status_code == (200 if i <= 4 else 403)
        assert (await client.post(path + "0", headers=nonce)).status_code == 200
        assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_chat_uses_real_commands_without_external_clients(pg_sessions, monkeypatch, tmp_path):
    from config import settings
    from sandbox import chat
    from services import authz_service, command_registry, command_usage_service, runtime, timer_service
    from utils import cooldowns, delays

    await setup_profile(pg_sessions, monkeypatch, "demo")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(settings, "TWITCH_PRIMARY_CHANNEL", "sandboxstreamer")
    monkeypatch.setattr(runtime, "BOT_ENABLED", True)
    monkeypatch.setattr(authz_service, "_actor_cache", {})
    monkeypatch.setattr(cooldowns, "_cooldowns", {})
    monkeypatch.setattr(cooldowns, "_channel_cooldowns", {})
    monkeypatch.setattr(delays, "CHAT_DELAY_MULTIPLIER", 0)
    monkeypatch.setattr(command_registry, "COMMANDS_INFO", {})
    monkeypatch.setattr(command_registry, "COMMAND_ALIASES", {})
    monkeypatch.setattr(command_usage_service, "COMMANDS_INFO", command_registry.COMMANDS_INFO)
    from sandbox.sources import Sources
    sources = Sources()
    for module, name, provider in sources.bindings():
        monkeypatch.setattr(module, name, provider)
    app = worker.make_app()
    local = chat.LocalChat()
    local.mount(app)
    async with pg_sessions() as db:
        await command_usage_service.ensure_bot_commands(db)
    path = "/api/sandbox/chat"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=worker.ORIGIN,
                                 headers={"origin": worker.ORIGIN, "x-sandbox-key": "unit-test"}) as client:
        status = (await client.get("/api/sandbox")).json()

        async def login(actor):
            r = await client.post(f"/api/sandbox/session/{actor}", headers={"X-CSRF-Token": status["csrf"]})
            assert r.status_code == 200
            client.headers["X-CSRF-Token"] = client.cookies["sf_sandbox_csrf"]

        async def send(message, reply=None):
            before = local.history[-1]["id"] if local.history else ""
            response = await client.post(path, json={"text": message, "reply_to": reply})
            assert response.status_code == 200, response.text
            entries = (await client.get(path, params={"after": before})).json()["items"]
            assert entries[0]["kind"] == "user"
            assert not any("Ошибка команды" in entry["text"] for entry in entries)
            return entries[-1]

        assert (await client.post(path, json={"text": "hello"})).status_code == 401
        await login(5)
        assert (await client.post(path, json={"text": "!старт"}, headers={"X-CSRF-Token": "wrong"})).status_code == 403
        assert (await client.post(path, json={"text": "!", "role": "admin"})).status_code == 422
        assert (await client.post(path, json={"text": " "})).status_code == 422
        assert (await client.post(path, json={"text": "x" * 501})).status_code == 422
        assert (await client.post(path, json={"text": "!r", "reply_to": "missing"})).status_code == 409
        assert (await send("!неткоманды"))["kind"] == "system"
        original = await send("Ghbdtn")
        assert "Привет" in (await send("!r", original["id"]))["text"]
        assert "Тихая гавань" in (await send("!ИГРА Тихая гавань · 1"))["text"]
        assert "HowLongToBeat" in (await send("!hltb Тихая гавань · 1"))["text"]
        assert (await send("!help игры"))["kind"] == "bot"
        assert (await send("!команды"))["kind"] == "system"
        assert (await send("!отбой"))["kind"] == "system"
        assert runtime.BOT_ENABLED
        assert (await send("!gpt привет"))["kind"] == "system"
        assert (await send("!рек Остров фонарей"))["kind"] == "bot"
        await login(3)
        assert "Локальный ответ" in (await send("!gpt привет"))["text"]
        assert (await send("!кино + Свет маяка"))["kind"] == "bot"
        assert "Таймер" in (await send("!таймер 1м проверка"))["text"]
        assert timer_service._current
        try:
            assert timer_service._current.text == "проверка"
        finally:
            timer_service._current.task.cancel()
        await send("!отбой")
        assert not runtime.BOT_ENABLED
        assert "выключен" in (await send("!игры"))["text"]
        await send("!старт")
        assert runtime.BOT_ENABLED

    async with pg_sessions() as db:
        assert await db.scalar(text("""
            SELECT count(*) FROM game_recommendations r JOIN games g ON g.id=r.game_id
            WHERE r.user_id=5 AND g.name='Остров фонарей'
        """)) == 1
        assert await db.scalar(text("""
            SELECT count(*) FROM command_usage_logs c JOIN chat_messages m USING(twitch_message_id)
            JOIN bot_commands b ON b.id=c.command_id
            WHERE m.user_id=5 AND c.invoked_name='игра' AND b.name='игры'
        """)) == 1


async def test_stream_events_and_recording(pg_sessions, monkeypatch):
    from commands.time_runtime import _load_active_session
    from config import settings
    from sandbox.chat import LocalChat, local_hltb
    from sandbox.stream import StreamSimulator
    from services import authz_service

    await setup_profile(pg_sessions, monkeypatch, "demo")
    monkeypatch.setattr(settings, "TWITCH_PRIMARY_CHANNEL", "sandboxstreamer")
    monkeypatch.setattr(settings, "STREAM_MIN_AGGREGATE_SECONDS", 0)
    monkeypatch.setattr(authz_service, "_actor_cache", {})
    app = worker.make_app()
    chat = LocalChat()
    simulator = StreamSimulator(chat)
    simulator.mount(app)
    path = "/api/sandbox/stream"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=worker.ORIGIN,
                                 headers={"origin": worker.ORIGIN, "x-sandbox-key": "unit-test"}) as client:
        nonce = (await client.get("/api/sandbox")).json()["csrf"]
        uid = None

        async def login(actor):
            response = await client.post(f"/api/sandbox/session/{actor}", headers={"X-CSRF-Token": nonce})
            assert response.status_code == 200

        async def emit(action, expected=200, **kwargs):
            response = await client.post(path, json={"action": action, "stream_id": uid, **kwargs},
                                         headers={"X-CSRF-Token": client.cookies["sf_sandbox_csrf"]})
            assert response.status_code == expected, response.text
            return response.json()

        await login(5)
        await emit("online", 403)
        await login(3)
        assert (await client.post(path, json={"action": "online"})).status_code == 403
        await emit("offline", 409)
        await emit("online", 422, viewers=-1)
        first = await emit("online")
        uid = first["stream_id"]
        assert first["live"] and first["samples"] == 1
        await emit("online", 409)
        await emit("offline", 409, stream_id="stale")
        await emit("advance")
        assert (await _load_active_session())["category_name"] == first["category"]
        assert first["category"] in await local_hltb(None)
        await login(6)
        await emit("reward", 403)
        await login(5)
        await emit("offline", 403)
        assert (await emit("follow"))["followers"] == first["followers"] + 1
        await emit("reward")
        assert (await emit("subscribe"))["log"][0]["event"] == "channel.subscribe"
        await login(2)
        changed = await emit("update", category="Лунный экспресс · 2", title="Финал", viewers=71)
        assert changed["title"] == "Финал"
        assert changed["segments"] == [first["category"], "Лунный экспресс · 2"]
        restored = StreamSimulator(chat)
        await restored.restore()
        assert restored.state == {k: v for k, v in changed.items() if k != "log"}
        await emit("advance")
        await emit("raid", 422, viewers=0)
        assert (await emit("raid", viewers=4))["peak"] == 75
        done = await emit("offline")
        assert not done["live"] and done["status"] == "aggregated"
        assert await _load_active_session() is None
        async with pg_sessions() as db:
            assert await db.scalar(text("SELECT count(*) FROM twitch_reward_redemptions WHERE user_id=5")) == 1
            assert await db.scalar(text("SELECT count(*) FROM stream_games WHERE stream_id=:id"),
                                   {"id": done["stream_db_id"]}) == 2
        assert (await client.get(f"/api/sandbox/vod/{done['stream_db_id']}")).status_code == 404
        assert (await emit("vod"))["vod"]
        video = await client.get(f"/api/sandbox/vod/{done['stream_db_id']}")
        # The recording uses the original broadcast title, like runtime finalization.
        assert video.status_code == 200 and first["title"] in video.text
        await emit("vod", 409)
        assert (await emit("online"))["stream_id"] != uid


@pytest.mark.parametrize("media", ["text", "video"])
async def test_virtual_channel_lifecycle(pg_sessions, monkeypatch, media):
    from unittest.mock import Mock
    from backend.routers import telegram_post_edit
    from config import settings
    from sandbox.channel import Channel
    from sandbox.chat import LocalChat
    from sandbox.stream import StreamSimulator
    from services import authz_service
    from telegram import service

    await setup_profile(pg_sessions, monkeypatch, "empty")
    monkeypatch.setattr(settings, "STREAM_MIN_AGGREGATE_SECONDS", 0)
    monkeypatch.setattr(settings, "TWITCH_PRIMARY_CHANNEL", "sandboxstreamer")
    monkeypatch.setattr(authz_service, "_actor_cache", {})
    forbidden = Mock(side_effect=AssertionError("External client in Sandbox"))
    monkeypatch.setattr(service, "Bot", forbidden)
    monkeypatch.setattr(service, "fetch_vods_for_stream", forbidden)
    monkeypatch.setattr(telegram_post_edit, "_twitch_lookup", forbidden)
    app = worker.make_app()
    simulator = StreamSimulator(LocalChat())
    simulator.mount(app)
    from sandbox.sources import Sources, Scenario
    sources = Sources()
    channel = Channel(simulator, sources.vod)
    channel.mount(app)
    with pytest.raises(RuntimeError):
        await channel.service.start()
    with pytest.raises(ValueError):
        await channel.service.bot.edit_message_text(chat_id=123)
    path = "/api/sandbox/telegram"
    stream = "/api/sandbox/stream"
    admin = "/api/v1/admin/telegram/post-stream/"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=worker.ORIGIN,
                                 headers={"origin": worker.ORIGIN, "x-sandbox-key": "unit-test"}) as client:
        nonce = (await client.get("/api/sandbox")).json()["csrf"]

        async def login(actor):
            response = await client.post(f"/api/sandbox/session/{actor}", headers={"X-CSRF-Token": nonce})
            assert response.status_code == 200

        async def post(url, expected=200, **body):
            r = await client.post(url, json=body, headers={"X-CSRF-Token": client.cookies["sf_sandbox_csrf"]})
            assert r.status_code == expected, r.text
            return r.json()

        async def read():
            return (await client.get(path)).json()

        await login(5)
        assert (await client.get(path)).status_code == 403
        await post(path, 403, text="test")
        await login(4)
        assert (await client.post(path, json={"text": "test"})).status_code == 403
        updated = await client.patch(admin + "settings", json={"delay_seconds": 0},
                                     headers={"X-CSRF-Token": client.cookies["sf_sandbox_csrf"]})
        assert updated.status_code == 200 and updated.json()["delay_seconds"] == 0
        assert (await post(admin + "settings/reset"))["delay_seconds"] == 660
        async with pg_sessions() as db:
            assert await db.scalar(text("SELECT updated_by_user_id FROM telegram_post_edit_settings")) == 4
        await post(path, 422, chat_id=123, text="test")
        await post(path, 422, text="🎬" * 513, media="video")
        original = "Эфир https://twitch.tv/sandboxstreamer"
        item = (await post(path, text=original, media=media))["posts"][0]
        await post(path, text="Новость без ссылки")
        await login(3)
        live = await post(stream, action="online")
        await post(stream, action="offline", stream_id=live["stream_id"])
        job = (await read())["jobs"][0]
        assert job["post"] == item["id"] and job["status"] == "waiting"
        check = f"{path}/check/{job['id']}"
        if media == "video":
            sources.scenarios["twitch"] = Scenario(mode="429", once=True)
        first = (await post(check))["jobs"][0]
        if media == "video":
            assert "429" in first["error"]
        assert first["attempts"] == 1 and first["status"] == "waiting" and first["check_at"]
        await post(stream, action="vod", stream_id=live["stream_id"])
        await login(4)
        result = await post(check)
        edited = result["posts"][1]
        assert edited["status"] == "edited"
        assert edited["links"] == [f"{worker.ORIGIN}/api/sandbox/vod/{live['stream_db_id']}"]
        assert result["log"][0]["kind"] == "publish"
        await post(check, 409)
        await post(path, 409, message_id=item["message_id"], previous=original, text="stale")
        await post(admin + "undo", run_id=job["id"])
        await channel.service._process_commands()
        assert (await read())["posts"][1]["text"] == original
        assert (await post(admin + "check-vod", run_id=job["id"]))["available"]
        await post(admin + "publish", run_id=job["id"])
        await channel.service._process_commands()
        changed = await post(path, message_id=item["message_id"], previous=edited["text"], text="Исправлено")
        assert changed["posts"][1]["status"] == "skipped"
        await post(admin + "restore", 400, run_id=job["id"])
        await channel.service.process_due_jobs()
        assert (await read())["posts"][1]["text"] == "Исправлено"
        forbidden.assert_not_called()


async def test_sandbox_source_controls_and_catalog(pg_sessions, monkeypatch):
    from sandbox.sources import Sources
    from services import authz_service

    await setup_profile(pg_sessions, monkeypatch, "empty")
    monkeypatch.setattr(authz_service, "_actor_cache", {})
    sources = Sources()
    for module, name, provider in sources.bindings():
        monkeypatch.setattr(module, name, provider)
    app = worker.make_app()
    sources.mount(app)
    path = "/api/sandbox/sources"
    search = "/api/v1/recs/search?query=Demo"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=worker.ORIGIN,
                                 headers={"origin": worker.ORIGIN, "x-sandbox-key": "unit-test"}) as client:
        nonce = (await client.get("/api/sandbox")).json()["csrf"]

        async def login(actor):
            r = await client.post(f"/api/sandbox/session/{actor}", headers={"X-CSRF-Token": nonce})
            assert r.status_code == 200
            client.headers["X-CSRF-Token"] = client.cookies["sf_sandbox_csrf"]

        async def configure(provider, **kwargs):
            r = await client.put(f"{path}/{provider}", json=kwargs)
            assert r.status_code == 200, r.text

        await login(4)
        assert (await client.get(path)).status_code == 403
        assert (await client.post(path + "/import")).status_code == 403
        await login(3)
        assert (await client.put(path + "/igdb", headers={"X-CSRF-Token": "bad"}, json={})).status_code == 403
        assert (await client.put(path + "/igdb", json={"delay_ms": 3001})).status_code == 422
        assert (await client.put(path + "/igdb", json={"url": "https://invalid.example"})).status_code == 422
        assert (await client.put(path + "/telegram", json={})).status_code == 422
        await configure("igdb", mode="429", once=True)
        limited = await client.get(search)
        assert limited.status_code == 429 and limited.headers["retry-after"] == "2"
        assert (await client.get(search)).json()["candidates"][0]["title"] == "Demo"
        await configure("gpt", mode="503")
        assert (await client.post(path + "/import")).status_code == 503
        async with pg_sessions() as db:
            assert await db.scalar(text("SELECT count(*) FROM games")) == 0
        assert (await client.post(path + "/reset")).status_code == 200
        for _ in range(2):
            result = await client.post(path + "/import")
            assert result.status_code == 200, result.text
        state = (await client.get(path)).json()
        assert len(state["games"]) == 3
        async with pg_sessions() as db:
            for table in ("games", "game_metadata_igdb", "game_metadata_hltb", "game_twitch_categories"):
                assert await db.scalar(text(f"SELECT count(*) FROM {table}")) == 3
        game = f"/api/v1/games/{state['games'][0]['id']}"
        assert (await client.get(game)).status_code == 200
        assert (await client.post(game + "/refresh-igdb", json={"igdb_id": "880001"})).status_code == 200
        await configure("hltb", mode="503")
        assert (await client.post(game + "/refresh-hltb")).status_code == 502
        await configure("hltb", mode="ok")
        assert (await client.post(game + "/refresh-hltb")).status_code == 200
        assert (await client.post(path + "/export")).status_code == 200
        previous = sources.sheet
        assert len(previous) == 3
        await configure("sheets", mode="timeout", once=True)
        assert (await client.post(path + "/export")).status_code == 504
        assert sources.sheet is previous
        assert (await client.post(path + "/export")).status_code == 200
        assert [row["result"] for row in sources.state()["log"][:2]] == ["ok", "timeout"]


async def test_dashboard_scenarios_and_log_access(pg_sessions, monkeypatch):
    import asyncio
    from config import settings
    from sandbox.channel import Channel
    from sandbox.chat import LocalChat
    from sandbox.dashboard import Dashboard
    from sandbox.sources import Scenario, Sources
    from sandbox.stream import StreamSimulator
    from services import authz_service

    await setup_profile(pg_sessions, monkeypatch, "empty")
    monkeypatch.setattr(settings, "STREAM_MIN_AGGREGATE_SECONDS", 0)
    monkeypatch.setattr(settings, "TWITCH_PRIMARY_CHANNEL", "sandboxstreamer")
    monkeypatch.setattr(authz_service, "_actor_cache", {})
    app = worker.make_app()
    sources = Sources()
    simulator = StreamSimulator(LocalChat())
    channel = Channel(simulator, sources.vod)
    simulator.mount(app)
    channel.mount(app)
    dashboard = Dashboard(simulator, channel, sources)
    dashboard.mount(app)
    path = "/api/sandbox/dashboard"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=worker.ORIGIN,
                                 headers={"origin": worker.ORIGIN, "x-sandbox-key": "unit-test"}) as client:
        nonce = (await client.get("/api/sandbox")).json()["csrf"]

        async def login(actor):
            r = await client.post(f"/api/sandbox/session/{actor}", headers={"X-CSRF-Token": nonce})
            assert r.status_code == 200
            client.headers["X-CSRF-Token"] = client.cookies["sf_sandbox_csrf"]

        async def read():
            r = await client.get(path)
            assert r.status_code == 200, r.text
            return r.json()

        guest = await read()
        assert guest["actor"] == 0 and guest["profile"] == "empty" and guest["postgres"]
        assert guest["sources"] is None and guest["job"] is None
        await login(3)
        body = {"action": "broadcast", "stream_id": None}
        assert (await client.post(path, json=body, headers={"X-CSRF-Token": "bad"})).status_code == 403
        assert (await client.post(path, json={**body, "chat_id": 5})).status_code == 422
        r = await client.post(path, json=body)
        assert r.status_code == 200, r.text
        done = await read()
        assert done["job"]["status"] == "edited"
        assert done["stream"]["vod"] and not done["stream"]["live"]
        assert (await client.post(path, json=body)).status_code == 409  # stale page
        assert (await read())["job"]["id"] == done["job"]["id"]
        sources.scenarios["twitch"] = Scenario(mode="429", once=True)
        body["stream_id"] = done["stream"]["stream_id"]
        assert (await client.post(path, json=body)).status_code == 409
        retry = await read()
        assert retry["job"]["status"] == "waiting" and "429" in retry["job"]["error"]
        assert retry["stream"]["vod"] and retry["running"] is None
        assert (await client.post("/api/sandbox/telegram/check/" + str(retry["job"]["id"]))).status_code == 200
        assert (await read())["job"]["status"] == "edited"
        live = (await client.post("/api/sandbox/stream", json={
            "action": "online", "stream_id": retry["stream"]["stream_id"],
        })).json()
        assert (await client.post(path, json={**body, "stream_id": live["stream_id"]})).status_code == 409
        assert (await read())["stream"]["live"]
        sources.scenarios["sheets"] = Scenario(mode="503", once=True)
        assert (await client.post(path, json={"action": "catalog"})).status_code == 503
        sources.scenarios["gpt"] = Scenario(delay_ms=250, once=True)
        results = await asyncio.gather(*(client.post(path, json={"action": "catalog"}) for _ in range(2)))
        assert sorted(response.status_code for response in results) == [200, 409]
        admin = await read()
        assert len(admin["sources"]["games"]) == 3
        assert admin["sources"]["rows"] == 4  # The earlier broadcast also created its game.
        assert any(row[2] == done["stream"]["category"] for row in sources.sheet)
        assert {"scenario", "stream", "telegram", "sources"} <= {row["source"] for row in admin["events"]}
        assert any(row["error"] for row in admin["events"])
        for actor in (4, 5, 6):
            await login(actor)
            assert (await client.post(path, json={"action": "catalog"})).status_code == 403
            data = await read()
            assert data["sources"] is None and bool(data["job"]) == (actor == 4)
            allowed = {"stream", "chat", "telegram"} if actor == 4 else {"stream", "chat"}
            assert {row["source"] for row in data["events"]} <= allowed


async def test_lotto_sandbox_round(pg_sessions, monkeypatch, tmp_path):
    from config import settings
    from sandbox.chat import LocalChat
    from services import command_registry, runtime
    from services.lotto_service import rng

    await setup_profile(pg_sessions, monkeypatch, "empty")
    monkeypatch.setattr(settings, "TWITCH_PRIMARY_CHANNEL", "sandboxstreamer")
    monkeypatch.setattr(runtime, "BOT_ENABLED", True)
    monkeypatch.setattr(command_registry, "COMMANDS_INFO", {})
    monkeypatch.setattr(command_registry, "COMMAND_ALIASES", {})
    app = worker.make_app()
    monkeypatch.setenv("MEDIA_STORAGE_DIR", str(tmp_path / "media"))
    await app.state.vip.restore()
    chat = LocalChat()
    chat.mount(app)
    path = "/api/v1/interactive/lotto"
    fill = "/api/sandbox/lotto/fill"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=worker.ORIGIN,
                                 headers={"origin": worker.ORIGIN, "x-sandbox-key": "unit-test"}) as client:
        nonce = (await client.get("/api/sandbox")).json()["csrf"]

        async def login(actor):
            r = await client.post(f"/api/sandbox/session/{actor}", headers={"X-CSRF-Token": nonce})
            assert r.status_code == 200
            client.headers["X-CSRF-Token"] = client.cookies["sf_sandbox_csrf"]

        await login(2)
        action = {"action": "open", "turn": 0, "round_id": None}
        game = (await client.post(path, json=action)).json()
        action["round_id"] = game["round_id"]
        batch = {"round_id": game["round_id"], "count": 20}
        assert (await client.post(fill, json=batch, headers={"X-CSRF-Token": "wrong"})).status_code == 403
        await login(3)
        assert (await client.post(fill, json=batch)).status_code == 403
        assert (await client.post("/api/sandbox/chat", json={"text": "!лото"})).status_code == 200
        await login(1)
        for expected in (21, 41):
            response = await client.post(fill, json=batch)
            assert response.status_code == 200, response.text
            tickets = response.json()["tickets"]
            assert len({t["name"] for t in tickets}) == expected
            assert all(len(set(t["numbers"])) == 8 and min(t["numbers"]) >= 1
                       and max(t["numbers"]) <= 99 for t in tickets)
        assert (await client.post(fill, json={**batch, "count": 500})).status_code == 409
        assert (await client.post(path, json={**action, "action": "start"})).status_code == 200
        assert (await client.post(fill, json=batch)).status_code == 409
        target = tickets[1]
        draws = iter(target["numbers"][:4])
        monkeypatch.setattr(rng, "choice", lambda pool: next(draws))
        for turn in range(4):
            result = (await client.post(path, json={**action, "action": "draw", "turn": turn})).json()
        assert result["status"] == "finished"
        winner = result["history"][0]
        assert chat.history[-1]["kind"] == "bot"
        assert winner["name"] in chat.history[-1]["text"]
        prize = {"ticket_id": winner["id"], "days": 3}
        vip = "/api/sandbox/lotto/vip"
        people = (await client.get(vip)).json()["players"]
        viewer = next(row["id"] for row in people if row["name"] == winner["name"])

        async def simulate(action, user=viewer):
            response = await client.post(vip, json={"user": user, "action": action})
            assert response.status_code == 200, response.text
            return response.json()

        body = {"user": viewer, "action": "add"}
        assert (await client.post(vip, json=body, headers={"X-CSRF-Token": "wrong"})).status_code == 403
        directory = "/api/v1/vip/members"
        switch = "/api/v1/vip/status"
        assert not (await client.get(switch)).json()["enabled"]
        await simulate("add")
        assert (await client.get(directory)).json()["members"][0]["source"] == "external"
        assert (await client.post(path + "/vip", json=prize)).status_code == 409
        await simulate("remove")
        await simulate("buy", "demo-a")
        assert "Штраф" in str((await simulate("lose", "demo-b"))["events"])
        assert "VIP снят" in str((await simulate("win", "demo-b"))["events"])
        assert "Ответ потерян" in str((await simulate("uncertain", "demo-a"))["events"])
        assert (await client.post(path + "/vip", json=prize)).json()["history"][0]["vip_status"] == "active"
        assert (await client.post(path + "/vip", json=prize)).status_code == 409
        for kind in ("buy", "win", "lose"):
            result = await simulate(kind)
            assert result["events"][1] == "Баллы возвращены"
            assert next(p for p in result["players"] if p["id"] == viewer)["source"] == "lotto"
        snapshot = (await client.get(directory)).json()
        rows = {row["twitch_id"]: row for row in snapshot["members"]}
        assert rows[viewer]["source"] == "lotto" and rows[viewer]["expires_at"]
        assert rows["demo-b"]["position"] == 1 and rows["demo-b"]["granted_at"]
        assert rows["demo-a"]["source"] == "review"
        assert snapshot["missing"] == 0
        assert (await client.patch("/api/v1/vip/settings", json={"pool_size": 1})).status_code == 200
        enabled = (await client.patch(switch, json={"enabled": True})).json()
        assert enabled["enabled"] and enabled["mode"] == "steal"
        assert not (await client.patch(switch, json={"enabled": False})).json()["enabled"]
        await simulate("remove", "demo-b")
        assert (await client.get(directory)).json()["missing"] == 1
        await simulate("add", "demo-b")
        await login(5)
        assert (await client.get(directory)).status_code == 403
        await login(1)
        current = (await client.get(path)).json()["history"][0]
        decision = {"ticket_id": winner["id"], "revision": current["vip_revision"], "decision": "manual"}
        url = path + "/vip/decision"
        assert (await client.post(url, json=decision, headers={"X-CSRF-Token": "wrong"})).status_code == 403
        await login(3)
        assert (await client.get(vip)).status_code == 403
        assert (await client.post(vip, json=body)).status_code == 403
        assert (await client.post(url, json=decision)).status_code == 403
        await login(2)
        assert (await client.post(url, json=decision)).json()["history"][0]["vip_status"] == "manual"
        assert (await client.post(url, json=decision)).status_code == 409
        restored = worker.make_app().state.vip
        await restored.restore()
        assert restored.roles == app.state.vip.roles
        assert viewer in restored.roles
        assert (await client.post(vip, json={"user": viewer, "action": "expire"})).status_code == 409


async def test_recap_uses_local_twitch_and_releases_session(pg_sessions, monkeypatch):
    from backend.routers import events
    from sandbox.sources import Scenario, Sources
    from services import recap_service

    await setup_profile(pg_sessions, monkeypatch, "demo")
    async with pg_sessions.begin() as db:
        await db.execute(text("UPDATE chat_messages SET created_at = '2026-07-01'"))
        await db.execute(text("UPDATE streams SET started_at = '2026-07-01', duration_minutes = id + 10"))
        await db.execute(text("UPDATE streams SET duration_minutes = 0 WHERE id = 1"))
        await db.execute(text("DELETE FROM chat_messages WHERE stream_id = 2 AND user_id % 2 = 0"))
    sources = Sources()
    for module, name, provider in sources.bindings():
        monkeypatch.setattr(module, name, provider)
    lookup = recap_service.lookup

    async def offline(resource, ids):
        assert not db.in_transaction()
        return await lookup(resource, ids)

    monkeypatch.setattr(recap_service, "lookup", offline)
    async with pg_sessions() as db:
        data = await events.get_recap(db, 2)
        assert db.in_transaction() and data["chatters"][0]["twitch_id"]
        recap = await events.recap(db, 2)
        assert len(recap.marathons) == 5
        assert [s.stream_id for s in recap.loudest] == [3, 4, 5, 6, 7]
        assert recap.loudest[0].messages_per_second == pytest.approx(20 / (13 * 60))
        assert recap.chatters[0].image_url == "/sandbox/avatar.svg"
        assert "twitch_id" not in recap.model_dump()["chatters"][0]
        awards = await events.clips(db)
        assert len(awards.clips) == 6 and awards.clipmakers[0].count == 2
        assert all(row.url.startswith("/dev#") for row in awards.clips)
        assert all(row.creator_name and row.creator_user_id for row in awards.clips)
        sources.scenarios["twitch"] = Scenario(mode="timeout", once=True)
        assert (await events.recap(db, 2)).chatters[0].image_url is None
        sources.scenarios["twitch"] = Scenario(mode="503", once=True)
        with pytest.raises(events.HTTPException) as exc:
            await events.clips(db)
        assert exc.value.status_code == 503 and exc.value.detail["code"] == "clips_unavailable"
