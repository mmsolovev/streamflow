from __future__ import annotations

from datetime import datetime
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from telegram import handlers


class FakeResult:
    def __init__(self, scalar=None):
        self.scalar = scalar

    def scalar_one_or_none(self):
        return self.scalar


class FakeSession:
    def __init__(self, results=()):
        self.results = iter(results)
        self.committed = False
        self.added = []
        self.deleted = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def execute(self, _statement):
        return next(self.results)

    async def commit(self):
        self.committed = True

    def add(self, item):
        self.added.append(item)

    async def delete(self, item):
        self.deleted.append(item)


def _message(**overrides):
    values = {
        "chat": SimpleNamespace(id=-100123),
        "message_id": 45,
        "date": datetime(2026, 12, 1),
        "photo": [],
        "video": None,
        "document": None,
        "caption": None,
        "text": "Stream https://twitch.tv/channel",
        "caption_entities": None,
        "entities": None,
        "media_group_id": None,
        "forward_origin": None,
        "bot": SimpleNamespace(download=AsyncMock()),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        (_message(photo=[object()]), "photo"),
        (_message(video=object()), "video"),
        (_message(document=object()), "document"),
        (_message(), None),
    ],
)
def test_media_kind_selects_photo_video_document_or_text(message, expected):
    assert handlers.media_kind(message) == expected


def test_message_helpers_handle_channel_presence_entities_and_link_urls():
    msg = _message(
        chat=SimpleNamespace(id=-100),
        caption="💬TWITCH~",
        text=None,
        caption_entities=[
            {
                "type": "text_link",
                "offset": 2,
                "length": 7,
                "url": "https://twitch.tv/channel",
            }
        ],
    )

    assert handlers.has_channel_link(msg)
    assert handlers.entities_of(msg) == msg.caption_entities
    assert handlers.link_urls_of(msg) == ["https://twitch.tv/channel"]
    assert not handlers.has_channel_link(_message(chat=None))
    assert not handlers.has_channel_link(_message(message_id=None))


@pytest.mark.asyncio
async def test_record_announcement_forwards_normalized_message_fields(monkeypatch):
    record = AsyncMock(return_value=91)
    monkeypatch.setattr(handlers.announcements, "record_post", record)
    message = _message(
        photo=[object()],
        media_group_id="group",
        forward_origin=object(),
        entities=[
            {
                "type": "url",
                "offset": 7,
                "length": len("https://twitch.tv/channel"),
            }
        ],
    )

    result = await handlers.record_announcement(object(), message)

    assert result == 91
    record.assert_awaited_once()
    kwargs = record.await_args.kwargs
    assert kwargs["chat_id"] == -100123
    assert kwargs["message_id"] == 45
    assert kwargs["media_kind"] == "photo"
    assert kwargs["media_group_id"] == "group"
    assert kwargs["is_forward"] is True
    assert kwargs["link_urls"] == ["https://twitch.tv/channel"]


@pytest.mark.asyncio
async def test_new_channel_post_is_persisted_and_committed(monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(handlers, "AsyncSessionLocal", lambda: session)
    record = AsyncMock(return_value=3)
    photo = AsyncMock()
    monkeypatch.setattr(handlers, "record_announcement", record)
    monkeypatch.setattr(handlers, "_sync_announcement_photo", photo)
    message = _message()

    await handlers.on_channel_post(message)

    record.assert_awaited_once_with(session, message)
    photo.assert_awaited_once_with(session, message, 3)
    assert session.committed


@pytest.mark.asyncio
async def test_new_channel_post_ignores_messages_without_chat_or_id(monkeypatch):
    record = AsyncMock()
    monkeypatch.setattr(handlers, "record_announcement", record)

    await handlers.on_channel_post(_message(chat=None))

    record.assert_not_awaited()


@pytest.mark.asyncio
async def test_edited_unobserved_post_is_recorded_as_new(monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(handlers, "AsyncSessionLocal", lambda: session)
    monkeypatch.setattr(
        handlers.announcements, "get_by_chat_message", AsyncMock(return_value=None)
    )
    record = AsyncMock(return_value=7)
    photo = AsyncMock()
    monkeypatch.setattr(handlers, "record_announcement", record)
    monkeypatch.setattr(handlers, "_sync_announcement_photo", photo)

    await handlers.on_edited_channel_post(_message())

    record.assert_awaited_once()
    assert record.await_args.args[0] is session
    assert record.await_args.args[1].message_id == 45
    photo.assert_awaited_once()
    assert session.committed


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("incoming", "pending", "should_skip"),
    [
        ("Bot-edited announcement", None, False),
        ("Streamer changed this", None, True),
        ("Original restored", "Original restored", False),
        ("Streamer changed this", "Original restored", True),
    ],
)
async def test_edited_announcement_distinguishes_bot_echo_from_manual_edit(
    monkeypatch, incoming, pending, should_skip
):
    monkeypatch.setattr(handlers, "_sync_announcement_photo", AsyncMock())
    session = FakeSession([FakeResult(pending)])
    monkeypatch.setattr(handlers, "AsyncSessionLocal", lambda: session)
    existing = SimpleNamespace(
        id=8,
        edited_text="Bot-edited announcement",
        status="edited",
    )
    monkeypatch.setattr(
        handlers.announcements,
        "get_by_chat_message",
        AsyncMock(return_value=existing),
    )
    touch = AsyncMock()
    skipped = AsyncMock()
    monkeypatch.setattr(handlers.announcements, "touch_snapshots", touch)
    monkeypatch.setattr(handlers.announcements, "mark_skipped", skipped)

    await handlers.on_edited_channel_post(_message(text=incoming))

    touch.assert_awaited_once()
    assert skipped.await_count == int(should_skip)
    if should_skip:
        skipped.assert_awaited_once_with(
            session, announcement_id=8, reason="manual_edit"
        )
    assert session.committed


@pytest.mark.asyncio
async def test_photo_sync_saves_asset_and_updates_announcement_media(monkeypatch):
    existing = SimpleNamespace(asset_id=1, created_at=None)
    session = FakeSession([FakeResult(scalar=existing)])
    asset = SimpleNamespace(id=12)
    create_asset = AsyncMock(return_value=asset)
    monkeypatch.setattr(handlers, "create_file_asset", create_asset)

    async def download(_photo, destination):
        destination.write(b"image-bytes")

    photo = SimpleNamespace(file_unique_id="unique", file_id="file")
    message = _message(photo=[photo], bot=SimpleNamespace(download=AsyncMock(side_effect=download)))

    await handlers._sync_announcement_photo(session, message, announcement_id=4)

    create_asset.assert_awaited_once()
    assert create_asset.await_args.kwargs["data"] == b"image-bytes"
    assert existing.asset_id == 12
    assert existing.created_at is not None


@pytest.mark.asyncio
async def test_photo_sync_removes_existing_photo_when_post_no_longer_has_one():
    existing = SimpleNamespace(asset_id=1)
    session = FakeSession([FakeResult(scalar=existing)])

    await handlers._sync_announcement_photo(session, _message(photo=[]), announcement_id=4)

    assert session.deleted == [existing]
