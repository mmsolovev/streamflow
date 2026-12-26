"""Изолированные тесты token/streamer/twitch-ban сервисов без сети и БД."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import streamer_service, token_service, twitch_ban_service


class FakeResponse:
    def __init__(self, status=200, payload=None, text=""):
        self.status = status
        self._payload = payload or {}
        self._text = text

    async def json(self, content_type=None):
        return self._payload

    async def text(self):
        return self._text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False


class FakeHttpClient:
    def __init__(self, get_response=None, post_response=None):
        self.get_response = get_response
        self.post_response = post_response
        self.get_calls = []
        self.post_calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    def get(self, url, **kwargs):
        self.get_calls.append((url, kwargs))
        return self.get_response

    def post(self, url, **kwargs):
        self.post_calls.append((url, kwargs))
        return self.post_response


# --- token_service ---------------------------------------------------------


@pytest.fixture(autouse=True)
def isolate_bot_credentials(monkeypatch):
    for name in ("BOT_TOKEN_FILE", "BOT_TOKEN_READ_ONLY"):
        monkeypatch.delenv(name, raising=False)
    for name in ("TWITCH_TOKEN", "TWITCH_REFRESH_TOKEN"):
        monkeypatch.setenv(name, "")
    for name in ("CURRENT_ACCESS_TOKEN", "CURRENT_REFRESH_TOKEN"):
        monkeypatch.setattr(token_service, name, None)
    for name in ("TWITCH_ACCESS_TOKEN", "TWITCH_REFRESH_TOKEN", "TWITCH_TOKEN"):
        monkeypatch.setattr(token_service.settings, name, None)


def test_load_env_tokens_and_update_env_file(tmp_path, monkeypatch):
    env_path = tmp_path / ".env"
    env_path.write_text(
        "TWITCH_TOKEN=oauth:old\nTWITCH_REFRESH_TOKEN=refresh\nOTHER=1\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(token_service, "ENV_PATH", env_path)
    monkeypatch.setattr(token_service, "ENV_BACKUP_PATH", tmp_path / ".env.bak")
    token_service.set_current_tokens("old", "refresh")

    assert token_service._load_env_tokens() == ("old", "refresh")

    token_service.update_env_tokens("new", "new-refresh")

    text = env_path.read_text(encoding="utf-8")
    assert "TWITCH_TOKEN=oauth:new" in text
    assert "TWITCH_REFRESH_TOKEN=new-refresh" in text
    assert "OTHER=1" in text
    assert (tmp_path / ".env.bak").exists()


def test_update_env_tokens_appends_missing_lines(tmp_path, monkeypatch):
    env_path = tmp_path / ".env"
    env_path.write_text("OTHER=1\n", encoding="utf-8")
    monkeypatch.setattr(token_service, "ENV_PATH", env_path)
    monkeypatch.setattr(token_service, "ENV_BACKUP_PATH", tmp_path / ".env.bak")

    token_service.update_env_tokens("new", "refresh")

    text = env_path.read_text(encoding="utf-8")
    assert text.endswith("TWITCH_TOKEN=oauth:new\nTWITCH_REFRESH_TOKEN=refresh\n")


def test_load_env_tokens_missing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(token_service, "ENV_PATH", tmp_path / "missing.env")

    assert token_service._load_env_tokens() == (None, None)


@pytest.mark.asyncio
async def test_validate_token_handles_success_failure_and_exception(monkeypatch):
    monkeypatch.setattr(
        token_service.twitch_http,
        "client",
        lambda: FakeHttpClient(get_response=FakeResponse(status=200, payload={"login": "x"})),
    )
    assert await token_service.validate_token("t") == {"login": "x"}

    monkeypatch.setattr(
        token_service.twitch_http,
        "client",
        lambda: FakeHttpClient(get_response=FakeResponse(status=401)),
    )
    assert await token_service.validate_token("t") is None

    class Boom:
        def __init__(self):
            raise RuntimeError("network")

    monkeypatch.setattr(token_service.twitch_http, "client", Boom)
    with pytest.raises(RuntimeError, match="network"):
        await token_service.validate_token("t")


@pytest.mark.asyncio
async def test_refresh_access_token_handles_success_failure_and_exception(monkeypatch):
    monkeypatch.setattr(
        token_service.twitch_http,
        "client",
        lambda: FakeHttpClient(
            post_response=FakeResponse(status=200, payload={"access_token": "a"})
        ),
    )
    assert await token_service.refresh_access_token("r") == {"access_token": "a"}

    monkeypatch.setattr(
        token_service.twitch_http,
        "client",
        lambda: FakeHttpClient(post_response=FakeResponse(status=400, text="bad")),
    )
    assert await token_service.refresh_access_token("r") is None

    class Boom:
        def __init__(self):
            raise RuntimeError("network")

    monkeypatch.setattr(token_service.twitch_http, "client", Boom)
    assert await token_service.refresh_access_token("r") is None


@pytest.mark.asyncio
async def test_ensure_valid_token_returns_valid_or_raises(monkeypatch):
    monkeypatch.setattr(
        token_service,
        "get_current_tokens",
        lambda: ("access", "refresh"),
    )
    monkeypatch.setattr(token_service, "validate_token", AsyncMock(return_value={"login": "x"}))
    assert await token_service.ensure_valid_token() == "access"

    monkeypatch.setattr(token_service, "validate_token", AsyncMock(return_value=None))
    monkeypatch.setattr(token_service, "refresh_access_token", AsyncMock(return_value=None))
    with pytest.raises(RuntimeError, match="Token refresh failed"):
        await token_service.ensure_valid_token()

    monkeypatch.setattr(token_service, "get_current_tokens", lambda: (None, None))
    with pytest.raises(RuntimeError, match="TWITCH_TOKEN is not set"):
        await token_service.ensure_valid_token()

    monkeypatch.setattr(token_service, "get_current_tokens", lambda: ("bad", None))
    with pytest.raises(RuntimeError, match="TWITCH_REFRESH_TOKEN is not set"):
        await token_service.ensure_valid_token()


@pytest.mark.asyncio
async def test_ensure_valid_token_refreshes_and_updates_env_and_memory(monkeypatch, tmp_path):
    env_path = tmp_path / ".env"
    env_path.write_text("TWITCH_TOKEN=oauth:old\nTWITCH_REFRESH_TOKEN=old-r\n", encoding="utf-8")
    monkeypatch.setattr(token_service, "ENV_PATH", env_path)
    monkeypatch.setattr(token_service, "ENV_BACKUP_PATH", tmp_path / ".env.bak")
    token_service.set_current_tokens("old", "old-r")
    monkeypatch.setattr(token_service, "validate_token", AsyncMock(return_value=None))
    monkeypatch.setattr(
        token_service,
        "refresh_access_token",
        AsyncMock(return_value={"access_token": "new", "refresh_token": "new-r"}),
    )

    result = await token_service.ensure_valid_token()

    assert result == "new"
    assert token_service.get_current_tokens() == ("new", "new-r")
    import os

    assert os.environ["TWITCH_TOKEN"] == "oauth:new"
    assert os.environ["TWITCH_REFRESH_TOKEN"] == "new-r"


@pytest.mark.asyncio
async def test_try_refresh_token_branches(monkeypatch, tmp_path):
    monkeypatch.setattr(token_service, "get_current_tokens", lambda: ("a", None))
    assert await token_service.try_refresh_token() is None

    monkeypatch.setattr(token_service, "get_current_tokens", lambda: ("a", "r"))
    monkeypatch.setattr(token_service, "refresh_access_token", AsyncMock(return_value=None))
    assert await token_service.try_refresh_token() is None

    env_path = tmp_path / ".env"
    env_path.write_text("TWITCH_TOKEN=oauth:a\nTWITCH_REFRESH_TOKEN=r\n", encoding="utf-8")
    monkeypatch.setattr(token_service, "ENV_PATH", env_path)
    monkeypatch.setattr(token_service, "ENV_BACKUP_PATH", tmp_path / ".env.bak")
    monkeypatch.setattr(
        token_service,
        "refresh_access_token",
        AsyncMock(return_value={"access_token": "new", "refresh_token": "new-r"}),
    )
    token_service.set_current_tokens("a", "r")

    assert await token_service.try_refresh_token() == "new"
    assert (token_service.CURRENT_ACCESS_TOKEN, token_service.CURRENT_REFRESH_TOKEN) == (
        "new",
        "new-r",
    )


# --- streamer_service ------------------------------------------------------


def test_streamer_helpers_and_override(monkeypatch):
    monkeypatch.setattr(streamer_service, "RECOMMENDATIONS_STREAMER_LOGIN", "Tabula")
    monkeypatch.setattr(
        streamer_service,
        "get_backend_settings",
        lambda: SimpleNamespace(backend_streamer_id="42"),
    )
    monkeypatch.setattr(streamer_service, "SHEETS_STREAMER_ID", "99")
    streamer_service.invalidate_streamer_cache()

    assert streamer_service._pick_override() == 42
    assert streamer_service._from_rows([(1, "other"), (2, " tabula ")]) == 2
    assert streamer_service._from_rows([(1, "other")]) is None


def test_resolve_primary_streamer_id_sync_cache_override_and_missing(monkeypatch):
    streamer_service.invalidate_streamer_cache()
    monkeypatch.setattr(streamer_service, "_pick_override", lambda: 7)
    assert streamer_service.resolve_primary_streamer_id_sync() == 7
    assert streamer_service.resolve_primary_streamer_id_sync() == 7

    streamer_service.invalidate_streamer_cache()
    monkeypatch.setattr(streamer_service, "_pick_override", lambda: None)
    monkeypatch.setattr(streamer_service, "RECOMMENDATIONS_STREAMER_LOGIN", "tabula")
    session = SimpleNamespace(
        execute=lambda _stmt: SimpleNamespace(all=lambda: [(5, "Tabula")]),
        close=lambda: None,
    )
    assert streamer_service.resolve_primary_streamer_id_sync(session) == 5

    streamer_service.invalidate_streamer_cache()
    session = SimpleNamespace(
        execute=lambda _stmt: SimpleNamespace(all=lambda: []),
        close=lambda: None,
    )
    with pytest.raises(RuntimeError, match="Не найден основной стример"):
        streamer_service.resolve_primary_streamer_id_sync(session)


@pytest.mark.asyncio
async def test_resolve_primary_streamer_id_async_paths(monkeypatch):
    streamer_service.invalidate_streamer_cache()
    monkeypatch.setattr(streamer_service, "RECOMMENDATIONS_STREAMER_LOGIN", "tabula")
    monkeypatch.setattr(streamer_service, "_pick_override", lambda: None)
    session = SimpleNamespace(
        execute=AsyncMock(return_value=SimpleNamespace(all=lambda: [(8, "Tabula")])),
        close=AsyncMock(),
    )

    assert await streamer_service.resolve_primary_streamer_id(session) == 8
    session.close.assert_not_awaited()

    streamer_service.invalidate_streamer_cache()
    owned = SimpleNamespace(
        execute=AsyncMock(return_value=SimpleNamespace(all=lambda: [(9, "Tabula")])),
        close=AsyncMock(),
    )
    monkeypatch.setattr(streamer_service, "AsyncSessionLocal", lambda: owned)
    assert await streamer_service.resolve_primary_streamer_id() == 9
    owned.close.assert_awaited_once()


# --- twitch_ban_service ----------------------------------------------------


class BanFakeResult:
    def __init__(self, scalar=None, rows=()):
        self.scalar = scalar
        self.rows = list(rows)

    def scalar_one_or_none(self):
        return self.scalar

    def all(self):
        return self.rows


class BanFakeSession:
    def __init__(self, results=()):
        self.results = iter(results)
        self.added = []
        self.commits = 0
        self.rollbacks = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def execute(self, _stmt):
        return next(self.results)

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


def test_ban_is_fresh(monkeypatch):
    monkeypatch.setattr(twitch_ban_service, "_last_checked", {1: 100.0})
    monkeypatch.setattr(twitch_ban_service.time, "monotonic", lambda: 50.0)
    assert twitch_ban_service._is_fresh(1)
    assert not twitch_ban_service._is_fresh(2)


@pytest.mark.asyncio
async def test_check_twitch_ban_without_id_or_client_id(monkeypatch):
    assert await twitch_ban_service.check_twitch_ban("") is None
    monkeypatch.setattr(
        twitch_ban_service,
        "get_backend_settings",
        lambda: SimpleNamespace(twitch_client_id=None),
    )
    assert await twitch_ban_service.check_twitch_ban("42") is None


@pytest.mark.asyncio
async def test_check_twitch_ban_session_error_and_api_results(monkeypatch):
    settings = SimpleNamespace(twitch_client_id="client")
    monkeypatch.setattr(twitch_ban_service, "get_backend_settings", lambda: settings)
    db = BanFakeSession()
    monkeypatch.setattr(twitch_ban_service, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(
        twitch_ban_service,
        "resolve_primary_streamer_id",
        AsyncMock(side_effect=RuntimeError("no streamer")),
    )
    assert await twitch_ban_service.check_twitch_ban("42") is None
    assert db.rollbacks == 1

    monkeypatch.setattr(twitch_ban_service, "AsyncSessionLocal", lambda: BanFakeSession())
    monkeypatch.setattr(twitch_ban_service, "resolve_primary_streamer_id", AsyncMock(return_value=1))
    monkeypatch.setattr(
        twitch_ban_service, "get_streamer_access_token", AsyncMock(return_value="token")
    )
    monkeypatch.setattr(
        twitch_ban_service.aiohttp,
        "ClientSession",
        lambda timeout=None: FakeHttpClient(
            get_response=FakeResponse(status=200, payload={"data": [{"user_id": "42"}]})
        ),
    )
    assert await twitch_ban_service.check_twitch_ban("42") is True

    monkeypatch.setattr(
        twitch_ban_service.aiohttp,
        "ClientSession",
        lambda timeout=None: FakeHttpClient(get_response=FakeResponse(status=500)),
    )
    assert await twitch_ban_service.check_twitch_ban("42") is None

    class Boom:
        def __init__(self, timeout=None):
            raise twitch_ban_service.aiohttp.ClientError("network")

    monkeypatch.setattr(twitch_ban_service.aiohttp, "ClientSession", Boom)
    assert await twitch_ban_service.check_twitch_ban("42") is None


@pytest.mark.asyncio
async def test_sync_user_twitch_ban_fresh_path(monkeypatch):
    db = BanFakeSession()
    monkeypatch.setattr(twitch_ban_service, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(twitch_ban_service, "_is_fresh", lambda _uid: True)
    load = AsyncMock(return_value="restrictions")
    monkeypatch.setattr(twitch_ban_service, "load_restrictions", load)

    assert await twitch_ban_service.sync_user_twitch_ban(1, "42") == "restrictions"
    load.assert_awaited_once_with(db, 1)


@pytest.mark.asyncio
async def test_sync_user_twitch_ban_fail_open_and_fail_closed(monkeypatch):
    monkeypatch.setattr(twitch_ban_service, "_is_fresh", lambda _uid: False)
    monkeypatch.setattr(twitch_ban_service, "check_twitch_ban", AsyncMock(return_value=None))
    monkeypatch.setattr(twitch_ban_service, "TWITCH_BAN_FAIL_OPEN", True)
    db = BanFakeSession()
    monkeypatch.setattr(twitch_ban_service, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(
        twitch_ban_service, "load_restrictions", AsyncMock(return_value="ok")
    )
    assert await twitch_ban_service.sync_user_twitch_ban(1, "42") == "ok"
    assert twitch_ban_service._last_checked[1] > 0

    twitch_ban_service._last_checked.clear()
    monkeypatch.setattr(twitch_ban_service, "TWITCH_BAN_FAIL_OPEN", False)
    db = BanFakeSession([BanFakeResult(scalar=None)])
    monkeypatch.setattr(twitch_ban_service, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(
        twitch_ban_service, "load_restrictions", AsyncMock(return_value="banned")
    )
    assert await twitch_ban_service.sync_user_twitch_ban(2, "43") == "banned"
    restriction = db.added[0]
    assert restriction.user_id == 2
    assert restriction.reason == "Twitch ban check unavailable"
    assert db.commits == 1


@pytest.mark.asyncio
async def test_sync_user_twitch_ban_creates_updates_and_lifts_restriction(monkeypatch):
    monkeypatch.setattr(twitch_ban_service, "_is_fresh", lambda _uid: False)
    monkeypatch.setattr(twitch_ban_service, "RECOMMENDATIONS_STREAMER_LOGIN", "Tabula")
    monkeypatch.setattr(twitch_ban_service, "check_twitch_ban", AsyncMock(return_value=True))
    monkeypatch.setattr(
        twitch_ban_service, "load_restrictions", AsyncMock(return_value="r")
    )
    twitch_ban_service._last_checked.clear()

    create_db = BanFakeSession([BanFakeResult(scalar=None)])
    monkeypatch.setattr(twitch_ban_service, "AsyncSessionLocal", lambda: create_db)
    assert await twitch_ban_service.sync_user_twitch_ban(1, "42") == "r"
    created = create_db.added[0]
    assert created.channel == "tabula"
    assert created.reason == "Twitch ban"

    active = SimpleNamespace(
        checked_at=None, reason=None, lifted_at=None
    )
    update_db = BanFakeSession([BanFakeResult(scalar=active)])
    monkeypatch.setattr(twitch_ban_service, "AsyncSessionLocal", lambda: update_db)
    await twitch_ban_service.sync_user_twitch_ban(1, "42")
    assert active.reason == "Twitch ban"
    assert active.checked_at is not None
    assert update_db.added == []

    monkeypatch.setattr(twitch_ban_service, "check_twitch_ban", AsyncMock(return_value=False))
    lift_db = BanFakeSession([BanFakeResult(scalar=active)])
    monkeypatch.setattr(twitch_ban_service, "AsyncSessionLocal", lambda: lift_db)
    await twitch_ban_service.sync_user_twitch_ban(1, "42")
    assert active.lifted_at is not None
    assert lift_db.added == []


@pytest.mark.asyncio
async def test_sync_active_session_bans_iterates_rows(monkeypatch):
    db = BanFakeSession([BanFakeResult(rows=[(1, "42"), (2, "43")])])
    monkeypatch.setattr(twitch_ban_service, "AsyncSessionLocal", lambda: db)
    sync = AsyncMock(return_value="r")
    monkeypatch.setattr(twitch_ban_service, "sync_user_twitch_ban", sync)

    assert await twitch_ban_service.sync_active_session_bans() == 2
    assert sync.await_count == 2
    sync.assert_any_await(1, "42", force=True)
