from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from utils import telegram_channel_info, telegram_vod_link


class _ApiResponse:
    def __init__(self, payload):
        self.payload = payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def json(self):
        return self.payload


class _ApiSession:
    def __init__(self, payloads):
        self.payloads = iter(payloads)
        self.calls = []

    def post(self, url, *, params):
        self.calls.append((url, params))
        return _ApiResponse(next(self.payloads))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("@channel_name", "@channel_name"),
        ("https://t.me/channel_name/123", "@channel_name"),
        ("http://telegram.me/channel_name/", "@channel_name"),
        ("telegram.dog/channel_name", "@channel_name"),
        ("-100123", "-100123"),
        ("  ", ""),
    ],
)
def test_normalize_chat_ref_accepts_urls_usernames_and_numeric_ids(raw, expected):
    assert telegram_channel_info.normalize_chat_ref(raw) == expected


def test_load_bot_token_reads_env_then_env_file(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("OTHER=value\nTELEGRAM_BOT_TOKEN=file-token\n", encoding="utf-8")
    monkeypatch.setattr(telegram_channel_info, "PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)

    assert telegram_channel_info.load_bot_token() == "file-token"
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "environment-token")
    assert telegram_channel_info.load_bot_token() == "environment-token"
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN")
    env_file.unlink()
    with pytest.raises(RuntimeError, match="TELEGRAM_BOT_TOKEN"):
        telegram_channel_info.load_bot_token()


@pytest.mark.asyncio
async def test_call_api_returns_result_and_formats_conflict_errors():
    session = _ApiSession(
        [
            {"ok": True, "result": {"id": 3}},
            {"ok": False, "description": "Conflict: terminated by other getUpdates request"},
            {"ok": False, "description": "Bad Request", "error_code": 400},
        ]
    )

    assert await telegram_channel_info.call_api(session, "token", "getMe") == {"id": 3}
    with pytest.raises(RuntimeError, match="409 Conflict"):
        await telegram_channel_info.call_api(session, "token", "getUpdates")
    with pytest.raises(RuntimeError, match="Bad Request"):
        await telegram_channel_info.call_api(session, "token", "getChat")
    assert session.calls[0][0] == f"{telegram_channel_info.API_ROOT}/bottoken/getMe"


@pytest.mark.parametrize(
    ("member", "expected"),
    [
        ({"status": "member"}, False),
        ({"status": "administrator", "can_edit_messages": False}, False),
        ({"status": "administrator", "can_edit_messages": True, "can_post_messages": False}, True),
    ],
)
def test_print_chat_member_checks_admin_and_edit_permission(
    capsys, member, expected
):
    assert telegram_channel_info.print_chat_member(member, "bot_name") is expected
    output = capsys.readouterr().out
    assert "Вердикт" in output


def test_print_chat_formats_numeric_channel_id(capsys):
    telegram_channel_info.print_chat(
        {"id": -10012345, "type": "channel", "title": "Channel", "username": "channel"},
        "getChat",
    )

    output = capsys.readouterr().out
    assert "TELEGRAM_CHANNEL_ID=-10012345" in output
    assert "@channel" in output


def test_vod_link_describe_formats_post_snapshot():
    post = SimpleNamespace(
        caption_snapshot="  A  Telegram\nannouncement with a long title " * 3,
        text_snapshot=None,
        message_id=10,
        id=2,
        status="observed",
        media_kind="photo",
        posted_at=datetime(2026, 12, 1),
    )

    description = telegram_vod_link.describe(post)

    assert "message_id=10" in description
    assert "id=2" in description
    assert "media=photo" in description
    assert "A Telegram announcement" in description
    assert len(description.splitlines()[-1]) <= 84


class _Session:
    def __init__(self):
        self.committed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def commit(self):
        self.committed = True


@pytest.mark.asyncio
async def test_vod_link_main_default_path_only_lists_candidates(
    monkeypatch, capsys
):
    session = _Session()
    post = SimpleNamespace(
        id=2,
        message_id=99,
        posted_at=datetime(2026, 12, 1),
        text_snapshot="Announcement",
        caption_snapshot=None,
        is_forward=False,
        status="observed",
        media_kind=None,
    )
    monkeypatch.setattr(telegram_vod_link.sys, "argv", ["telegram_vod_link.py"])
    monkeypatch.setattr(
        telegram_vod_link,
        "TelegramService",
        lambda: SimpleNamespace(chat_id=-100123, channel_login="streamer"),
    )
    monkeypatch.setattr(telegram_vod_link.settings, "TELEGRAM_ENABLED", True)
    monkeypatch.setattr(telegram_vod_link.settings, "TELEGRAM_CHANNEL_URL", "https://twitch.tv/streamer")
    monkeypatch.setattr(telegram_vod_link.settings, "TELEGRAM_LINK_DOMAINS", ["twitch.tv"])
    monkeypatch.setattr(telegram_vod_link, "build_channel_link_matcher", lambda *_: "matcher")
    monkeypatch.setattr(telegram_vod_link, "AsyncSessionLocal", lambda: session)
    monkeypatch.setattr(
        telegram_vod_link.announcements,
        "recent_posts",
        AsyncMock(return_value=[post]),
    )
    monkeypatch.setattr(
        telegram_vod_link.announcements,
        "recent_bound_ids",
        AsyncMock(return_value=set()),
    )
    monkeypatch.setattr(
        telegram_vod_link,
        "pick_candidate",
        lambda candidates, **_: candidates[0],
    )

    await telegram_vod_link.main()

    output = capsys.readouterr().out
    assert "Кандидат по умолчанию: 99" in output
    assert "Укажи --message-id" in output
    assert "dry-run" not in output


@pytest.mark.asyncio
async def test_vod_link_main_announcement_id_is_dry_run_without_bot_api(
    monkeypatch, capsys
):
    session = _Session()
    post = SimpleNamespace(
        id=2,
        message_id=99,
        chat_id=-100123,
        posted_at=datetime(2026, 12, 1),
        text_snapshot="Announcement",
        caption_snapshot=None,
        is_forward=False,
        status="observed",
        manually_edited=False,
        media_kind=None,
    )
    monkeypatch.setattr(
        telegram_vod_link.sys,
        "argv",
        [
            "telegram_vod_link.py",
            "--announcement-id",
            "2",
            "--vod-url",
            "https://www.twitch.tv/videos/123",
        ],
    )
    monkeypatch.setattr(
        telegram_vod_link,
        "TelegramService",
        lambda: SimpleNamespace(chat_id=-100123, channel_login="streamer"),
    )
    monkeypatch.setattr(telegram_vod_link.settings, "TELEGRAM_ENABLED", True)
    monkeypatch.setattr(telegram_vod_link.settings, "TELEGRAM_CHANNEL_URL", "https://twitch.tv/streamer")
    monkeypatch.setattr(telegram_vod_link.settings, "TELEGRAM_LINK_DOMAINS", ["twitch.tv"])
    monkeypatch.setattr(telegram_vod_link, "build_channel_link_matcher", lambda *_: "matcher")
    monkeypatch.setattr(telegram_vod_link, "AsyncSessionLocal", lambda: session)
    monkeypatch.setattr(
        telegram_vod_link.announcements,
        "get_by_id",
        AsyncMock(return_value=post),
    )

    await telegram_vod_link.main()

    output = capsys.readouterr().out
    assert "Новый текст" in output
    assert "Это dry-run" in output
    assert "TELEGRAM_BOT_TOKEN" not in output
    assert session.committed is False
