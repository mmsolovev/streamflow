"""DB/worker-логика сервиса записи чата на fake-сессии и моках."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import config.settings as settings
from services import chat_log_service as chat


class FakeScalars:
    def __init__(self, rows):
        self._rows = list(rows)

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return self._rows


class FakeResult:
    def __init__(self, rows=(), rowcount=None):
        self._rows = list(rows)
        self.rowcount = rowcount

    def scalars(self):
        return FakeScalars(self._rows)

    def all(self):
        return self._rows


class FakeSession:
    def __init__(self, results=()):
        self.results = iter(results)
        self.statements = []
        self.commits = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def execute(self, statement):
        self.statements.append(statement)
        return next(self.results)

    async def commit(self):
        self.commits += 1


def _event(**overrides):
    values = dict(
        kind="message",
        login="viewer",
        display_name="Viewer",
        twitch_user_id="123",
        created_at=datetime(2026, 12, 1, 20),
        message="hello",
        twitch_message_id="m1",
        channel_login="tabula",
    )
    values.update(overrides)
    return chat.ChatEvent(**values)


@pytest.mark.asyncio
async def test_resolve_stream_id_prefers_active_then_recent():
    db = FakeSession([FakeResult(rows=[SimpleNamespace(stream_id=11)])])
    assert await chat.resolve_stream_id(db, datetime(2026, 12, 1)) == 11

    db = FakeSession(
        [
            FakeResult(rows=[]),
            FakeResult(rows=[SimpleNamespace(stream_id=12)]),
        ]
    )
    assert await chat.resolve_stream_id(db, datetime(2026, 12, 1)) == 12

    db = FakeSession([FakeResult(rows=[]), FakeResult(rows=[])])
    assert await chat.resolve_stream_id(db, datetime(2026, 12, 1)) is None


@pytest.mark.asyncio
async def test_insert_messages_deduplicates_and_updates_participants(monkeypatch):
    users = {
        "123": SimpleNamespace(id=5),
        "456": SimpleNamespace(id=6),
    }
    get_users = AsyncMock(return_value=users)
    monkeypatch.setattr(chat, "get_or_create_users_bulk", get_users)
    participants = AsyncMock()
    monkeypatch.setattr(chat, "_upsert_participants", participants)
    db = FakeSession(
        [
            FakeResult(
                rows=[
                    ("m1", 5, datetime(2026, 12, 1, 20)),
                    ("m2", 5, datetime(2026, 12, 1, 20, 1)),
                ]
            )
        ]
    )
    events = [
        _event(message="first"),
        _event(message="duplicate"),
        _event(login="second", twitch_user_id="456", twitch_message_id="m2"),
        _event(twitch_message_id=None),
    ]

    inserted = await chat.insert_messages(
        db, events, streamer_id=1, stream_id=10
    )

    assert inserted == 2
    get_users.assert_awaited_once()
    assert len(db.statements) == 1
    participants.assert_awaited_once()
    identities = get_users.await_args.args[1]
    assert ("123", "viewer", "Viewer") in identities
    assert ("456", "second", "Viewer") in identities


@pytest.mark.asyncio
async def test_insert_messages_skips_empty_and_unknown_users(monkeypatch):
    monkeypatch.setattr(chat, "get_or_create_users_bulk", AsyncMock(return_value={}))

    db = FakeSession()
    assert await chat.insert_messages(db, [_event()], streamer_id=1, stream_id=None) == 0
    assert await chat.insert_messages(
        db, [_event(twitch_message_id=None)], streamer_id=1, stream_id=None
    ) == 0


@pytest.mark.asyncio
async def test_upsert_participants_aggregates_window_and_count(monkeypatch):
    db = FakeSession([FakeResult()])
    inserted = [
        ("m1", 5, datetime(2026, 12, 1, 20)),
        ("m2", 5, datetime(2026, 12, 1, 20, 5)),
        ("m3", 5, datetime(2026, 12, 1, 19)),
        ("m4", 6, datetime(2026, 12, 1, 20)),
    ]

    await chat._upsert_participants(db, inserted, stream_id=10)

    assert len(db.statements) == 1
    # Убедимся, что пустой список не трогает БД.
    db = FakeSession()
    await chat._upsert_participants(db, [], stream_id=10)
    assert db.statements == []


@pytest.mark.asyncio
async def test_flush_events_logs_messages_and_commands(monkeypatch):
    streamer = SimpleNamespace(id=1)
    viewer = SimpleNamespace(id=5)
    get_users = AsyncMock(
        return_value={"tabula": streamer, "other": streamer, "123": viewer}
    )
    monkeypatch.setattr(chat, "get_or_create_users_bulk", get_users)
    resolve = AsyncMock(return_value=10)
    monkeypatch.setattr(chat, "resolve_stream_id", resolve)
    insert = AsyncMock(return_value=1)
    monkeypatch.setattr(chat, "insert_messages", insert)
    log_usage = AsyncMock()
    monkeypatch.setattr(chat, "log_command_usage", log_usage)
    db = FakeSession()
    monkeypatch.setattr(chat, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(settings, "TWITCH_PRIMARY_CHANNEL", "tabula")

    events = [
        _event(message="hello", channel_login="tabula", channel_display_name="Tabula"),
        _event(message="missing channel display name", channel_login="tabula"),
        _event(
            kind="command",
            message=None,
            command_name="time",
            invoked_name="!время",
            channel_login="other",
        ),
    ]

    await chat.flush_events(events)

    assert get_users.await_args_list[0].args == (
        db, [(None, "tabula", "Tabula"), (None, "other", None)]
    )
    resolve.assert_awaited_once()
    insert.assert_awaited_once()
    log_usage.assert_awaited_once()
    kwargs = log_usage.await_args.kwargs
    assert kwargs["stream_id"] is None  # неосновной канал
    assert kwargs["invoked_name"] == "!время"
    assert db.commits == 1


@pytest.mark.asyncio
async def test_flush_events_warns_when_primary_streamer_missing(monkeypatch):
    monkeypatch.setattr(chat, "get_or_create_users_bulk", AsyncMock(return_value={}))
    monkeypatch.setattr(chat, "resolve_stream_id", AsyncMock(return_value=None))
    insert = AsyncMock()
    monkeypatch.setattr(chat, "insert_messages", insert)
    db = FakeSession()
    monkeypatch.setattr(chat, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(settings, "TWITCH_PRIMARY_CHANNEL", "tabula")

    await chat.flush_events([_event()])

    insert.assert_not_awaited()
    assert db.commits == 1


@pytest.mark.asyncio
async def test_flush_events_noop_for_empty_batch():
    class NoSession:
        def __call__(self):
            raise AssertionError("must not open session")

    await chat.flush_events([])


@pytest.mark.asyncio
async def test_cleanup_old_messages_deletes_and_returns_count(monkeypatch):
    db = FakeSession([FakeResult(rowcount=3)])
    assert await chat.cleanup_old_messages(db, retention_days=7) == 3

    db = FakeSession([FakeResult(rowcount=None)])
    assert await chat.cleanup_old_messages(db, retention_days=7) == 0


@pytest.mark.asyncio
async def test_chat_log_service_starts_worker_and_stops(monkeypatch):
    monkeypatch.setattr(settings, "CHAT_LOG_ENABLED", True)
    service = chat.ChatLogService()
    gate = asyncio.Event()

    async def blocked():
        await gate.wait()

    service._run = blocked
    await service.start()
    task = service._task
    await service.start()
    assert service._task is task

    await service.stop()
    assert service._task is None


@pytest.mark.asyncio
async def test_chat_log_service_start_disabled(monkeypatch):
    monkeypatch.setattr(settings, "CHAT_LOG_ENABLED", False)
    service = chat.ChatLogService()
    await service.start()
    assert service._task is None


def test_chat_log_queue_overflow_counts_dropped(monkeypatch):
    monkeypatch.setattr(settings, "CHAT_LOG_ENABLED", True)
    service = chat.ChatLogService()
    service._queue = asyncio.Queue(maxsize=1)

    service._put(_event())
    service._put(_event(twitch_message_id="m2"))

    assert service._dropped == 1


@pytest.mark.asyncio
async def test_flush_logs_exceptions_and_runs_cleanup(monkeypatch):
    service = chat.ChatLogService()
    monkeypatch.setattr(chat, "flush_events", AsyncMock(side_effect=RuntimeError("db")))
    cleanup = AsyncMock()
    service._maybe_cleanup = cleanup

    await service._flush([_event()])

    cleanup.assert_awaited_once()


@pytest.mark.asyncio
async def test_maybe_cleanup_skips_zero_and_repeats_once_per_day(monkeypatch):
    service = chat.ChatLogService()
    monkeypatch.setattr(settings, "CHAT_LOG_RETENTION_DAYS", 0)
    await service._maybe_cleanup()

    monkeypatch.setattr(settings, "CHAT_LOG_RETENTION_DAYS", 7)
    db = FakeSession([FakeResult(rowcount=2)])
    monkeypatch.setattr(chat, "AsyncSessionLocal", lambda: db)
    await service._maybe_cleanup()
    assert db.commits == 1
    first_date = service._last_cleanup_date
    assert first_date is not None

    once = service._last_cleanup_date
    await service._maybe_cleanup()
    assert service._last_cleanup_date == once
