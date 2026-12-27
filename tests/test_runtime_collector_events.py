from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from runtime import collector as collector_module
from runtime.collector import RuntimeStreamCollector


class FakeResult:
    def __init__(self, *, rows=(), scalar=None):
        self.rows = list(rows)
        self.scalar = scalar

    def scalars(self):
        return self

    def all(self):
        return self.rows

    def scalar_one_or_none(self):
        return self.scalar


class FakeSession:
    def __init__(self, results=()):
        self.results = iter(results)
        self.statements = []
        self.commits = 0
        self.rollbacks = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def execute(self, statement):
        self.statements.append(statement)
        return next(self.results, FakeResult())

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


def _active_session(**overrides):
    session = {
        "stream_id": "broadcast",
        "stream_db_id": 10,
        "session_id": 20,
        "category_id": "old",
        "category_name": "Game A",
        "title": "Original",
        "title_start": "Original",
        "title_current": "Original",
        "title_history": [],
        "category_history": [],
        "game_segments": [
            {
                "category_id": "old",
                "category_name": "Game A",
                "started_at": "2026-12-01T20:00:00+00:00",
                "ended_at": None,
                "source": "bootstrap",
            }
        ],
        "collector": {"updated_at": "2026-12-01T20:00:00+00:00"},
        "last_sample_at": None,
        "samples_count": 0,
    }
    session.update(overrides)
    return session


def test_apply_channel_update_is_idempotent_and_closes_category_segment():
    collector = RuntimeStreamCollector(object())
    collector.active_session = _active_session()
    changed_at = datetime(2026, 12, 1, 21, 0)

    assert collector._apply_channel_update(
        title="Original",
        category_name="Game A",
        category_id="old",
        changed_at=changed_at,
    ) is False
    assert collector._apply_channel_update(
        title="New title",
        category_name=None,
        category_id=None,
        changed_at=changed_at,
    ) is False
    assert collector.active_session["title_current"] == "New title"
    assert collector.active_session["category_name"] == "Game A"

    assert collector._apply_channel_update(
        title="New title",
        category_name="Game B",
        category_id="new",
        changed_at=changed_at,
    ) is True
    assert collector.active_session["game_segments"][0]["ended_at"] == "2026-12-01T21:00:00+00:00"
    assert collector.active_session["game_segments"][1]["category_name"] == "Game B"
    assert collector.active_session["category_history"][-1]["category_id"] == "new"


def test_apply_channel_update_without_active_session_is_ignored():
    collector = RuntimeStreamCollector(object())
    collector.active_session = None

    assert collector._apply_channel_update(
        title="Title",
        category_name="Game",
        category_id="1",
        changed_at=datetime(2026, 12, 1),
    ) is False


@pytest.mark.asyncio
async def test_listener_notifications_accept_sync_and_async_callbacks_and_isolate_errors():
    collector = RuntimeStreamCollector(object())
    observed = []
    async_listener = AsyncMock()

    def sync_listener(payload):
        observed.append(payload["stream_id"])

    def failing_listener(_payload):
        raise RuntimeError("listener failed")

    collector.add_finalize_listener(sync_listener)
    collector.add_finalize_listener(sync_listener)
    collector.add_finalize_listener(async_listener)
    collector.add_finalize_listener(failing_listener)
    await collector._notify_finalize_listeners({"stream_id": "s1"})

    assert collector.finalize_listeners.count(sync_listener) == 1
    assert observed == ["s1"]
    async_listener.assert_awaited_once_with({"stream_id": "s1"})

    online = AsyncMock()
    collector.add_online_listener(online)
    collector.add_online_listener(online)
    await collector._notify_online_listeners({"stream_id": "s2"})
    assert collector.online_listeners.count(online) == 1
    online.assert_awaited_once_with({"stream_id": "s2"})


@pytest.mark.asyncio
async def test_handle_channel_update_persists_event_sample_then_applies_metadata(
    monkeypatch,
):
    db_session = SimpleNamespace(status="collecting")
    db = FakeSession([FakeResult()])
    monkeypatch.setattr(collector_module, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(
        collector_module.repository, "get_session_by_stream", AsyncMock(return_value=db_session)
    )
    monkeypatch.setattr(
        collector_module.repository,
        "get_latest_sample_values",
        AsyncMock(return_value=(123, 456)),
    )
    insert = AsyncMock(return_value=True)
    monkeypatch.setattr(collector_module.repository, "insert_sample", insert)
    collector = RuntimeStreamCollector(object())
    collector.active_session = _active_session()
    sync_category = AsyncMock()
    monkeypatch.setattr(collector, "_sync_runtime_category", sync_category)
    sync_participants = AsyncMock()
    monkeypatch.setattr(collector, "_sync_runtime_participants_from_titles", sync_participants)
    update = SimpleNamespace(title="Updated", category_name="Game B", category_id=22)

    await collector.handle_channel_update(update)

    insert.assert_awaited_once()
    assert insert.await_args.kwargs["viewers"] == 123
    assert insert.await_args.kwargs["followers"] == 456
    assert insert.await_args.kwargs["source"] == "eventsub.channel_update"
    assert collector.active_session["title_current"] == "Updated"
    assert collector.active_session["category_name"] == "Game B"
    sync_category.assert_awaited_once_with(
        category_name="Game B",
        category_id="22",
        source="eventsub.channel_update",
    )
    sync_participants.assert_awaited_once()
    assert db.commits == 1


@pytest.mark.asyncio
async def test_handle_channel_update_ignores_missing_or_noncollecting_sessions(monkeypatch):
    collector = RuntimeStreamCollector(object())
    collector.active_session = _active_session()
    db = FakeSession()
    monkeypatch.setattr(collector_module, "AsyncSessionLocal", lambda: db)
    insert = AsyncMock()
    monkeypatch.setattr(collector_module.repository, "insert_sample", insert)

    collector.active_session["stream_db_id"] = None
    await collector.handle_channel_update(SimpleNamespace(category_id="2", title="t", category_name="g"))
    assert db.statements == []

    collector.active_session["stream_db_id"] = 10
    monkeypatch.setattr(
        collector_module.repository,
        "get_session_by_stream",
        AsyncMock(return_value=SimpleNamespace(status="finalized")),
    )
    await collector.handle_channel_update(SimpleNamespace(category_id="2", title="t", category_name="g"))
    insert.assert_not_awaited()


@pytest.mark.asyncio
async def test_capture_runtime_sample_matches_stream_and_disables_failed_follower_sampling(
    monkeypatch,
):
    db_session = SimpleNamespace(status="collecting")
    db = FakeSession([FakeResult()])
    monkeypatch.setattr(collector_module, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(
        collector_module.repository, "get_session_by_stream", AsyncMock(return_value=db_session)
    )
    insert = AsyncMock(return_value=True)
    monkeypatch.setattr(collector_module.repository, "insert_sample", insert)
    monkeypatch.setattr(
        collector_module.sampler, "fetch_followers_count", AsyncMock(return_value=None)
    )
    collector = RuntimeStreamCollector(object())
    collector.active_session = _active_session()
    collector.broadcaster_id = 7
    sync_category = AsyncMock()
    monkeypatch.setattr(collector, "_sync_runtime_category", sync_category)
    sync_participants = AsyncMock()
    monkeypatch.setattr(collector, "_sync_runtime_participants_from_titles", sync_participants)
    live = SimpleNamespace(
        id="broadcast",
        viewer_count=50,
        title="Live title",
        game_name="Game B",
        game_id=22,
    )

    await collector.capture_runtime_sample(stream_snapshot=live, reason="test")

    assert collector.followers_sampling_enabled is False
    insert.assert_awaited_once()
    assert insert.await_args.kwargs["viewers"] == 50
    assert insert.await_args.kwargs["followers"] is None
    assert collector.active_session["samples_count"] == 1
    assert collector.active_session["category_id"] == "22"
    sync_participants.assert_awaited_once()
    sync_category.assert_awaited_once()


@pytest.mark.asyncio
async def test_capture_runtime_sample_skips_mismatched_stream_without_data(monkeypatch):
    collector = RuntimeStreamCollector(object())
    collector.active_session = _active_session()
    collector.followers_sampling_enabled = False
    monkeypatch.setattr(collector_module, "AsyncSessionLocal", Mock())

    await collector.capture_runtime_sample(
        stream_snapshot=SimpleNamespace(
            id="different",
            viewer_count=100,
            title="other",
            game_name="Other",
            game_id="2",
        )
    )

    collector_module.AsyncSessionLocal.assert_not_called()


@pytest.mark.asyncio
async def test_capture_runtime_sample_does_not_extend_session_when_live_snapshot_is_missing(
    monkeypatch,
):
    collector = RuntimeStreamCollector(object())
    collector.active_session = _active_session()
    collector.broadcaster_id = 7
    monkeypatch.setattr(
        collector_module.sampler,
        "fetch_followers_count",
        AsyncMock(return_value=123),
    )
    monkeypatch.setattr(collector_module, "AsyncSessionLocal", Mock())

    await collector.capture_runtime_sample(
        stream_snapshot=None,
        reason="sampling.loop",
        fetch_live=False,
    )

    collector_module.AsyncSessionLocal.assert_not_called()
    assert collector.active_session["last_sample_at"] is None


def test_handle_follow_is_noop_without_active_session():
    collector = RuntimeStreamCollector(object())
    collector.active_session = None

    collector.handle_follow(SimpleNamespace())


@pytest.mark.asyncio
async def test_handle_stream_offline_without_active_session_does_not_finalize():
    collector = RuntimeStreamCollector(object())
    collector.active_session = None
    finalize = AsyncMock()
    collector.finalize_active_session = finalize

    await collector.handle_stream_offline()

    finalize.assert_not_awaited()


@pytest.mark.asyncio
async def test_stream_online_duplicate_only_samples_and_keeps_loop(monkeypatch):
    collector = RuntimeStreamCollector(object())
    collector.active_session = _active_session()
    snapshot = SimpleNamespace(id="broadcast", started_at=datetime(2026, 12, 1))
    capture = AsyncMock()
    ensure = AsyncMock()
    collector.capture_runtime_sample = capture
    collector.ensure_sampling_started = ensure

    await collector.handle_stream_online(SimpleNamespace(id="broadcast"), snapshot)

    capture.assert_awaited_once_with(
        stream_snapshot=snapshot, reason="stream.online.duplicate"
    )
    ensure.assert_awaited_once_with(initial_stream=snapshot)


@pytest.mark.asyncio
async def test_stream_online_starts_new_session_and_notifies_listeners(monkeypatch):
    collector = RuntimeStreamCollector(object())
    collector.active_session = None
    stream = SimpleNamespace(
        id="new-broadcast",
        started_at=datetime(2026, 12, 1),
        title="Title",
        game_name="Game",
        game_id=3,
    )
    start = AsyncMock()
    collector._start_session_from_stream = start
    collector.capture_runtime_sample = AsyncMock()
    collector.ensure_sampling_started = AsyncMock()
    listener = AsyncMock()
    collector.add_online_listener(listener)
    reconnect = AsyncMock(return_value=False)
    collector._try_reconnect = reconnect

    await collector.handle_stream_online(SimpleNamespace(id="new-broadcast"), stream)

    start.assert_awaited_once_with(stream, source="eventsub.stream_online")
    collector.capture_runtime_sample.assert_awaited_once_with(
        stream_snapshot=stream, reason="stream.online"
    )
    collector.ensure_sampling_started.assert_awaited_once()
    listener.assert_awaited_once_with(
        {"stream_id": "new-broadcast", "started_at": stream.started_at}
    )


@pytest.mark.asyncio
async def test_stream_online_reconnect_notifies_and_does_not_create_new_session():
    collector = RuntimeStreamCollector(object())
    collector.active_session = _active_session()
    stream = SimpleNamespace(id="new-broadcast", started_at=datetime(2026, 12, 1))
    collector._try_reconnect = AsyncMock(return_value=True)
    collector.capture_runtime_sample = AsyncMock()
    collector.ensure_sampling_started = AsyncMock()
    collector._start_session_from_stream = AsyncMock()
    listener = AsyncMock()
    collector.add_online_listener(listener)

    await collector.handle_stream_online(SimpleNamespace(id="new-broadcast"), stream)

    collector.capture_runtime_sample.assert_awaited_once_with(
        stream_snapshot=stream, reason="stream.online.reconnect"
    )
    collector._start_session_from_stream.assert_not_awaited()
    listener.assert_awaited_once()


@pytest.mark.asyncio
async def test_try_reconnect_rolls_back_when_repository_rejects(monkeypatch):
    collector = RuntimeStreamCollector(object())
    collector.active_session = _active_session()
    db = FakeSession()
    monkeypatch.setattr(collector_module, "AsyncSessionLocal", lambda: db)
    session_row = SimpleNamespace(id=20)
    monkeypatch.setattr(
        collector_module.repository, "get_session_by_stream", AsyncMock(return_value=session_row)
    )
    monkeypatch.setattr(
        collector_module.repository, "reopen_session_for_reconnect", AsyncMock(return_value=False)
    )

    assert await collector._try_reconnect("new") is False
    assert db.rollbacks == 1
    assert collector.active_session["stream_id"] == "broadcast"


@pytest.mark.asyncio
async def test_try_reconnect_replaces_active_snapshot_on_success(monkeypatch):
    collector = RuntimeStreamCollector(object())
    collector.active_session = _active_session()
    db = FakeSession()
    monkeypatch.setattr(collector_module, "AsyncSessionLocal", lambda: db)
    session_row = SimpleNamespace(id=20)
    monkeypatch.setattr(
        collector_module.repository, "get_session_by_stream", AsyncMock(return_value=session_row)
    )
    monkeypatch.setattr(
        collector_module.repository, "reopen_session_for_reconnect", AsyncMock(return_value=True)
    )
    new_snapshot = {"stream_id": "new"}
    monkeypatch.setattr(
        collector_module.repository, "build_session_snapshot", AsyncMock(return_value=new_snapshot)
    )

    assert await collector._try_reconnect("new") is True
    assert collector.active_session is new_snapshot
    assert db.commits == 1


@pytest.mark.asyncio
async def test_ensure_sampling_started_calls_initial_sample_and_deduplicates_task():
    collector = RuntimeStreamCollector(object())
    collector.active_session = _active_session()
    initial = SimpleNamespace(id="broadcast")
    capture = AsyncMock()
    collector.capture_runtime_sample = capture
    gate = asyncio.Event()

    async def blocked_loop():
        await gate.wait()

    collector._sampling_loop = blocked_loop
    await collector.ensure_sampling_started(initial_stream=initial)
    task = collector.sampling_task
    await collector.ensure_sampling_started(initial_stream=initial)

    assert collector.sampling_task is task
    assert capture.await_count == 2
    await collector._stop_sampling()
    assert collector.sampling_task is None


@pytest.mark.asyncio
async def test_finalize_active_session_persists_snapshot_and_notifies(monkeypatch):
    collector = RuntimeStreamCollector(object())
    collector.active_session = _active_session()
    collector.sampling_task = None
    db = FakeSession([FakeResult()])
    monkeypatch.setattr(collector_module, "AsyncSessionLocal", lambda: db)
    runtime_row = SimpleNamespace(id=20)
    monkeypatch.setattr(
        collector_module.repository, "get_session_by_stream", AsyncMock(return_value=runtime_row)
    )
    snapshot = {"stream_id": "broadcast"}
    finalize = AsyncMock(return_value=snapshot)
    monkeypatch.setattr(collector_module.repository, "finalize_session", finalize)
    collector.capture_runtime_sample = AsyncMock()
    listener = AsyncMock()
    collector.add_finalize_listener(listener)

    result = await collector.finalize_active_session(
        ended_at="2026-12-01T20:01:00+00:00",
        reason="test",
    )

    assert result is snapshot
    assert collector.active_session is None
    finalize.assert_awaited_once()
    assert db.commits == 1
    listener.assert_awaited_once_with(snapshot)


def test_collector_iso_makes_naive_values_utc_aware():
    assert collector_module._iso(datetime(2026, 12, 1, 20)) == "2026-12-01T20:00:00+00:00"
    assert collector_module._iso(datetime(2026, 12, 1, 20, tzinfo=timezone.utc)) == "2026-12-01T20:00:00+00:00"
