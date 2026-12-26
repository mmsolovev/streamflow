"""Compose-style bootstrap and rotation without a real token or Twitch client."""
import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from cryptography.fernet import Fernet

from backend.security import token_crypto
from backend.config import BackendSettings
from services import bot_token_store as store, token_service as tokens


def test_empty_optional_compose_settings_use_defaults(monkeypatch):
    monkeypatch.setenv("BACKEND_CORS_ORIGINS", "")
    monkeypatch.setenv("BACKEND_STREAMER_ID", "")
    settings = BackendSettings(_env_file=None)
    assert settings.backend_cors_origins == []
    assert settings.backend_streamer_id is None


@pytest.fixture
def volume(tmp_path, monkeypatch):
    path = tmp_path / "bot.enc"
    monkeypatch.setenv("BOT_TOKEN_FILE", str(path))
    monkeypatch.setenv("BOT_ID", "123")
    monkeypatch.setenv("TWITCH_TOKEN", "oauth:initial")
    monkeypatch.setenv("TWITCH_REFRESH_TOKEN", "first-refresh")
    monkeypatch.delenv("BOT_TOKEN_READ_ONLY", raising=False)
    monkeypatch.setattr(tokens, "ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr(tokens, "CURRENT_ACCESS_TOKEN", None)
    monkeypatch.setattr(tokens, "CURRENT_REFRESH_TOKEN", None)
    monkeypatch.setattr(tokens, "_rotation", asyncio.Lock())
    monkeypatch.setattr(tokens.settings, "BOT_ID", "123")
    for name in ("TWITCH_ACCESS_TOKEN", "TWITCH_TOKEN", "TWITCH_REFRESH_TOKEN"):
        monkeypatch.setattr(tokens.settings, name, None)
    key = SimpleNamespace(token_encryption_key=Fernet.generate_key().decode())
    monkeypatch.setattr(token_crypto, "get_backend_settings", lambda: key)
    monkeypatch.setattr(tokens, "validate_token", AsyncMock(return_value={"user_id": "123"}))
    monkeypatch.setattr(tokens, "refresh_access_token", AsyncMock(return_value={
        "access_token": "rotated-access", "refresh_token": "rotated-refresh",
    }))
    return path


@pytest.mark.parametrize("prefix", ["", "oauth:"])
async def test_bootstrap_without_dotenv(volume, monkeypatch, prefix):
    monkeypatch.setenv("TWITCH_TOKEN", prefix + "initial")
    assert await tokens.ensure_valid_token() == "initial"
    tokens.validate_token.assert_awaited_once_with("initial")
    tokens.refresh_access_token.assert_not_awaited()
    assert not tokens.ENV_PATH.exists()


@pytest.mark.parametrize("replace_refresh", [True, False])
async def test_rotation_survives_restart_with_stale_environment(volume, replace_refresh):
    if not replace_refresh:
        tokens.refresh_access_token.return_value.pop("refresh_token")
    tokens.validate_token.side_effect = [None, {"user_id": "123"}, {"user_id": "123"}]
    assert await tokens.ensure_valid_token() == "rotated-access"
    assert b"rotated" not in volume.read_bytes()
    assert not tokens.ENV_PATH.exists()
    tokens.CURRENT_ACCESS_TOKEN = tokens.CURRENT_REFRESH_TOKEN = None
    os.environ.update(TWITCH_TOKEN="oauth:initial", TWITCH_REFRESH_TOKEN="first-refresh")
    assert await tokens.ensure_valid_token() == "rotated-access"
    expected = "rotated-refresh" if replace_refresh else "first-refresh"
    assert tokens.settings.TWITCH_REFRESH_TOKEN == expected
    assert os.environ["TWITCH_REFRESH_TOKEN"] == expected
    tokens.refresh_access_token.assert_awaited_once_with("first-refresh")


async def test_concurrent_and_late_unauthorized_responses_rotate_once(volume):
    async def refresh(_):
        await asyncio.sleep(0)
        return {"access_token": "fresh"}

    tokens.refresh_access_token.side_effect = refresh
    answers = await asyncio.gather(*(tokens.try_refresh_token() for _ in range(10)))
    assert answers == ["fresh"] * 10
    assert await tokens.try_refresh_token("initial") == "fresh"
    tokens.refresh_access_token.assert_awaited_once()


async def test_twitchio_and_read_only_backend_share_the_latest_pair(volume, monkeypatch):
    from core.bot import Bot

    event = SimpleNamespace(user_id="987", token="sdk-token", refresh_token="sdk-refresh")
    await Bot.event_token_refreshed(None, event)
    assert not volume.exists()
    event.user_id = "123"
    await Bot.event_token_refreshed(None, event)
    monkeypatch.setenv("BOT_TOKEN_READ_ONLY", "1")
    assert await tokens.try_refresh_token("sdk-token") is None
    store.write_pair(volume, "new-token", "new-refresh")
    assert await tokens.try_refresh_token("sdk-token") == "new-token"
    tokens.refresh_access_token.assert_not_awaited()


@pytest.mark.parametrize("failure", ["auth", "chat", None])
async def test_compose_readiness_requires_auth_and_chat(volume, monkeypatch, failure):
    from core.bot import Bot

    marker = volume.parent / "ready"
    marker.touch()
    monkeypatch.setenv("BOT_READY_FILE", str(marker))
    fake = SimpleNamespace(
        commands_loaded=True, commands={}, bot_id="123", add_token=AsyncMock(),
        eventsub_service=SimpleNamespace(connected=True, subscriptions={
            "stream.online": True, "channel.chat.message.test": failure != "chat",
        }),
    )
    if failure == "auth":
        fake.add_token.side_effect = RuntimeError("invalid")
    for name in ("telegram_service", "stats_aggregation_worker", "recording_archive_sync_worker",
                 "clip_archive_sync_worker", "chat_log_service", "chatter_presence_sync_worker",
                 "vip_steal_worker", "seventv_worker"):
        setattr(fake, name, SimpleNamespace(start=AsyncMock()))
    await Bot.event_ready(fake)
    assert marker.exists() == (failure is None)
    assert fake.telegram_service.start.await_count == int(failure is None)


async def test_invalid_store_never_falls_back_to_environment(volume, monkeypatch):
    volume.write_text("corrupt", encoding="utf-8")
    with pytest.raises(ValueError):
        await tokens.ensure_valid_token()
    store.write_pair(volume, "saved", "saved-refresh")
    monkeypatch.setenv("BOT_ID", "456")
    with pytest.raises(RuntimeError, match="different account"):
        await tokens.ensure_valid_token()
    tokens.validate_token.assert_not_awaited()


async def test_write_failure_preserves_previous_pair(volume, monkeypatch):
    store.write_pair(volume, "previous", "previous-refresh")

    def fail(*_):
        raise OSError("disk full")

    monkeypatch.setattr(store.os, "replace", fail)
    with pytest.raises(OSError, match="disk full"):
        await tokens.try_refresh_token()
    assert store.read_pair(volume) == tokens.get_current_tokens() == ("previous", "previous-refresh")
    assert list(volume.parent.iterdir()) == [volume]


async def test_validation_outage_does_not_rotate(volume):
    tokens.validate_token.side_effect = RuntimeError("unavailable")
    with pytest.raises(RuntimeError, match="unavailable"):
        await tokens.ensure_valid_token()
    tokens.refresh_access_token.assert_not_awaited()


async def test_wrong_twitch_account_cannot_replace_pair(volume):
    tokens.validate_token.side_effect = [None, {"user_id": "999"}]
    with pytest.raises(RuntimeError, match="BOT_ID"):
        await tokens.ensure_valid_token()
    assert not volume.exists()


@pytest.mark.skipif(os.name != "posix", reason="Linux Compose volume lock")
def test_exclusive_linux_writer(volume):
    with store.exclusive_bot_store():
        with pytest.raises(RuntimeError, match="Another bot"), store.exclusive_bot_store():
            pytest.fail("second bot acquired the volume")
    with store.exclusive_bot_store():
        assert not volume.exists()
