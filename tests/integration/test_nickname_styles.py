import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
from sqlalchemy import text

from backend.app import create_app
from backend.repositories.nickname_styles import lookup
from database.models import NicknameStyle
from services import nickname_styles as styles
from services.chat_log_service import build_message_event


async def test_style_cache_handles_chat_and_lease(pg_sessions, monkeypatch):
    start = styles.now()
    async with pg_sessions.begin() as db:
        await db.execute(text("INSERT INTO users(id,twitch_user_id) VALUES (1, '123')"))
        await db.execute(text("INSERT INTO user_profiles(user_id,login,is_current) VALUES (1,'TeSt',true)"))
        payload = SimpleNamespace(
            chatter=SimpleNamespace(id="123", name="test"), broadcaster=SimpleNamespace(name="tabula"),
            colour=SimpleNamespace(html="#BBAA99"), timestamp=start, text="hello", id="msg",
        )
        event = build_message_event(payload, is_command=False)
        await styles.save_chat_colors(db, [event])
        event.created_at -= timedelta(minutes=1)
        event.chat_color = "#AABBCC"
        await styles.save_chat_colors(db, [event])
    paints = AsyncMock(return_value={"123": {"background": "linear-gradient(red,blue)", "shadow": ""}})
    colors = AsyncMock()
    monkeypatch.setattr(styles, "fetch_paints", paints)
    monkeypatch.setattr(styles, "fetch_colors", colors)
    app = create_app()
    app.state.styles = styles.StyleWorker()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
        result = await client.get("/api/v1/users/styles", params={"keys": ["test", "i:999", "missing"]})
        assert result.json()["test"]["color"] == "#BBAA99"
        assert result.json()["test"]["pending"]
        assert list(app.state.styles.pending) == ["123"]
        assert (await client.get("/api/v1/users/styles", params={"keys": ["test"] * 51})).status_code == 422
        await asyncio.gather(styles.refresh(["123"]), styles.refresh(["123"]))
        paints.assert_awaited_once()
        colors.assert_not_called()
        cached = (await client.get("/api/v1/users/styles?keys=test")).json()["test"]
        assert cached["paint"]["background"] == "linear-gradient(red,blue)"
        assert not cached["pending"]
    async with pg_sessions.begin() as db:
        row = await db.get(NicknameStyle, "123")
        row.refresh_at = start
    paints.side_effect = TimeoutError()
    await styles.refresh(["123"])
    async with pg_sessions() as db:
        data, ids = await lookup(db, ["test"])
        assert not ids
        assert data["test"]["paint"] == cached["paint"]


async def test_helix_batch_caches_missing_paints(pg_sessions, monkeypatch):
    monkeypatch.setattr(styles.twitch_service, "CLIENT_ID", "test")
    monkeypatch.setattr(styles.twitch_service, "CLIENT_SECRET", "test")
    monkeypatch.setattr(styles, "fetch_paints", AsyncMock(return_value={"11": None, "22": None}))
    colors = AsyncMock(return_value={"11": "#FF9900", "22": None})
    monkeypatch.setattr(styles, "fetch_colors", colors)
    await styles.refresh(["11", "22"])
    await styles.refresh(["11", "22"])
    colors.assert_awaited_once()
    async with pg_sessions() as db:
        assert (await db.get(NicknameStyle, "11")).color == "#FF9900"
        assert (await db.get(NicknameStyle, "22")).refresh_at > styles.now() + timedelta(hours=23)
