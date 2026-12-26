from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call

import pytest
from sqlalchemy import select

from services import clip_sync as sync_clips
from database.db import AsyncSessionLocal
from database.models import (
    ChannelChatterPresence, Clip, ClipSyncJob, Stream, StreamRuntimeSample, StreamRuntimeSession,
)
from services import chatter_presence_service as presence, clip_archive_sync_service as archive
from services import recording_archive_sync_service as recordings
from runtime import collector, queries
from pipeline.load import load_clips


NOW = datetime(2026, 10, 12, 20)


@pytest.fixture(autouse=True)
def isolate(pg_session, monkeypatch):
    def session():
        return AsyncSessionLocal(bind=pg_session.bind, join_transaction_mode="create_savepoint")

    for service in (presence, archive, collector, queries, load_clips):
        monkeypatch.setattr(service, "AsyncSessionLocal", session)
    for service in (presence, archive):
        monkeypatch.setattr(service, "logger", Mock())
    monkeypatch.setattr(archive, "_now", lambda: NOW)
    monkeypatch.setattr(archive.settings, "TWITCH_CLIP_METRICS_BATCH_SIZE", 100)
    monkeypatch.setattr(archive.settings, "TWITCH_CLIP_BACKFILL_MAX_RUN_SECONDS", 60)
    monkeypatch.setattr(sync_clips, "sync_clips_window", AsyncMock(return_value=1))
    monkeypatch.setattr(sync_clips, "refresh_clip_metrics", AsyncMock(return_value=1))
    monkeypatch.setattr(sync_clips, "purge_deleted_clips", AsyncMock(return_value=0))


async def test_paginated_presence_upsert(pg_session, monkeypatch):
    monkeypatch.setattr(presence.settings, "TWITCH_CHATTERS_CHANNEL", "Main")
    monkeypatch.setattr(presence, "_resolve_channel_and_moderator", AsyncMock(return_value=("1", "main", "2")))
    alice = {"user_id": "10", "user_login": "alice"}
    bob = {"user_id": "11", "user_login": "bob"}
    get = AsyncMock(side_effect=[
        {"data": [alice, {}], "pagination": {"cursor": "next"}},
        {"data": [alice, bob]}, {"data": [alice]}, {"data": [alice]}, {},
    ])
    monkeypatch.setattr(presence, "_helix_get", get)
    later = NOW + timedelta(minutes=30)
    monkeypatch.setattr(presence, "_utcnow", Mock(side_effect=[NOW, later, NOW, later]))
    assert await presence.sync_chatters_once() == {"broadcaster": "main", "chatters": 2, "pages": 2}
    assert get.await_args.args[1]["after"] == "next"
    await presence.sync_chatters_once()
    await presence.sync_chatters_once()
    assert (await presence.sync_chatters_once())["chatters"] == 0
    assert await presence.find_last_seen(" ALICE ") == later
    assert await presence.find_last_seen("bob") == NOW
    assert await presence.find_last_seen(" ") is None
    rows = (await pg_session.scalars(select(ChannelChatterPresence))).all()
    assert len(rows) == 2 and all(row.first_seen_at == NOW for row in rows)


@pytest.fixture
async def stream(pg_session):
    row = Stream(started_at=NOW - timedelta(hours=4), ended_at=NOW - timedelta(hours=1))
    pg_session.add(row)
    await pg_session.commit()
    return row


async def test_post_stream_retry_and_idempotency(pg_session, stream, monkeypatch):
    monkeypatch.setattr(archive.settings, "TWITCH_CLIP_FINAL_REFRESH_DELAY_SECONDS", 720)
    worker = archive.ClipArchiveSyncWorker()
    snapshot = {"stream_db_id": stream.id, "ended_at": stream.ended_at.isoformat() + "Z"}
    await worker.on_stream_finalized({"ended_at": "invalid"})
    await worker.on_stream_finalized(snapshot)
    await worker.on_stream_finalized(snapshot)
    sync = sync_clips.sync_clips_window
    sync.side_effect = [TimeoutError("offline"), 1]
    await worker._process_due_stream_jobs()
    job = (await pg_session.scalars(select(ClipSyncJob))).one()
    assert job.status == "pending" and job.last_error == "offline" and job.check_at > NOW
    await worker._process_due_stream_jobs()
    assert sync.await_count == 1
    monkeypatch.setattr(archive, "_now", lambda: job.check_at)
    await worker._process_due_stream_jobs()
    await worker.on_stream_finalized(snapshot)
    await pg_session.refresh(job)
    assert job.status == "completed" and job.last_error is None
    assert sync.await_count == 2


async def test_vod_sync_only_treats_collecting_session_as_live(pg_session, stream):
    worker = recordings.RecordingArchiveSyncWorker()
    assert not await worker._is_stream_live()
    runtime = StreamRuntimeSession(stream_id=stream.id, twitch_stream_id="100", started_at=stream.started_at)
    pg_session.add(runtime)
    await pg_session.commit()
    assert await worker._is_stream_live()
    runtime.status = "finalized"
    await pg_session.commit()
    assert not await worker._is_stream_live()


async def test_job_recovery(pg_session, stream):
    worker = archive.ClipArchiveSyncWorker()
    pg_session.add(StreamRuntimeSession(stream_id=stream.id, twitch_stream_id="100", status="finalized",
                                      started_at=stream.started_at, ended_at=stream.ended_at, finalized_at=NOW))
    await pg_session.commit()
    await worker._recover_recent_finalizations()
    job = (await pg_session.scalars(select(ClipSyncJob))).one()
    assert job.status == "pending"
    job.status = "running"
    job.updated_at = NOW - timedelta(hours=1)
    await pg_session.commit()
    await worker._recover_recent_finalizations()
    await pg_session.refresh(job)
    assert job.status == "running"
    await archive.ClipArchiveSyncWorker()._recover_recent_finalizations()
    await pg_session.refresh(job)
    assert job.status == "pending" and job.check_at == NOW


async def test_resumable_history_and_live_pause(pg_session, stream):
    worker = archive.ClipArchiveSyncWorker()
    stream.started_at = NOW - timedelta(days=8)
    await pg_session.commit()
    sync = sync_clips.sync_clips_window
    await worker._drain_historical_backfill()
    mid = stream.started_at + archive.BACKFILL_WINDOW
    assert sync.await_args_list == [call(stream.started_at, mid), call(mid, NOW - archive.BACKFILL_LAG)]
    pg_session.add(StreamRuntimeSession(stream_id=stream.id, twitch_stream_id="123", started_at=NOW))
    await pg_session.commit()
    assert await worker._current_live_stream_id() == stream.id
    worker._sync_historical_backfill = AsyncMock()
    await worker._drain_historical_backfill()
    worker._sync_historical_backfill.assert_not_awaited()


@pytest.mark.parametrize("task", ["_sync_historical_backfill", "_sync_recent_clips"])
async def test_sync_backoff(task, stream):
    worker = archive.ClipArchiveSyncWorker()
    sync = sync_clips.sync_clips_window
    sync.side_effect = TimeoutError()
    with pytest.raises(TimeoutError):
        await getattr(worker, task)()
    await getattr(worker, task)()
    assert sync.await_count == 1


async def test_overlapping_recent_windows(monkeypatch):
    worker = archive.ClipArchiveSyncWorker()
    await worker._sync_recent_clips()
    later = NOW + timedelta(minutes=10)
    monkeypatch.setattr(archive, "_now", lambda: later)
    await worker._sync_recent_clips()
    assert sync_clips.sync_clips_window.await_args_list == [
        call(NOW - archive.EVENT_RECOVERY_AGE, NOW), call(NOW - archive.CLIP_CREATED_AT_OVERLAP, later),
    ]


@pytest.mark.parametrize("live", [True, False])
async def test_metrics_age_and_rate_limits(pg_session, stream, live):
    for name, days in [("new", 0), ("old", 8), ("gone", 0)]:
        pg_session.add(Clip(stream_id=stream.id, external_id=name, title=name, url="https://example.org/" + name,
                            created_at=NOW - timedelta(days=days), deleted_at=NOW if name == "gone" else None))
    await pg_session.commit()
    worker = archive.ClipArchiveSyncWorker()
    refresh = worker._refresh_live_metrics if live else worker._refresh_important_metrics
    await refresh()
    await refresh()
    sync_clips.refresh_clip_metrics.assert_awaited_once()
    assert set(sync_clips.refresh_clip_metrics.await_args.args[0]) == ({"new"} if live else {"new", "old"})
    sync_clips.purge_deleted_clips.assert_awaited_once_with(older_than_days=0)


@pytest.mark.parametrize("live", [True, False])
async def test_clip_poll_selects_metrics_and_skips_backfill(live, monkeypatch):
    worker = archive.ClipArchiveSyncWorker()
    worker._current_live_stream_id = AsyncMock(return_value=1 if live else None)
    worker._drain_historical_backfill = AsyncMock()
    worker._refresh_live_metrics = AsyncMock()
    worker._refresh_important_metrics = AsyncMock()

    async def finish(_):
        worker._stopping = True

    monkeypatch.setattr(archive, "asyncio", SimpleNamespace(sleep=finish))
    await worker._run()
    archive.logger.exception.assert_not_called()
    assert worker._refresh_live_metrics.await_count == int(live)
    assert worker._refresh_important_metrics.await_count == int(not live)
    worker._drain_historical_backfill.assert_not_awaited()
    sync_clips.sync_clips_window.assert_awaited_once()


@pytest.mark.parametrize("restart", ["same", "new", "offline"])
async def test_collector_restart_and_clip_scheduling(pg_session, restart, monkeypatch):
    first = SimpleNamespace(id="111", started_at=NOW, title="First", game_name="Game", game_id="42",
                            viewer_count=101)
    other = SimpleNamespace(id="222", started_at=NOW + timedelta(days=1), title="Next",
                            game_name="Game", game_id="42", viewer_count=201)
    next_stream = {"same": first, "new": other, "offline": None}[restart]
    monkeypatch.setattr(collector.sampler, "fetch_live_stream_with_refresh",
                        AsyncMock(side_effect=[first, next_stream]))
    monkeypatch.setattr(collector.sampler, "fetch_followers_count", AsyncMock(return_value=500))
    monkeypatch.setattr("services.game_metadata_service.sync_runtime_category", AsyncMock(return_value=1))
    monkeypatch.setattr("pipeline.load.load_participants.sync_stream_participants_from_titles",
                        AsyncMock(return_value=True))
    monkeypatch.setattr("pipeline.load.load_stream_games.sync_stream_tags", AsyncMock())
    monkeypatch.setattr(collector, "get_logger", Mock(return_value=Mock()))
    monkeypatch.setattr(collector.repository, "logger", Mock())
    monkeypatch.setattr(collector.settings, "STREAM_MIN_AGGREGATE_SECONDS", 60)
    online = AsyncMock()
    finalized = AsyncMock()
    for index in range(2):
        runtime = collector.RuntimeStreamCollector(Mock())
        sampled_at = (other.started_at if index and restart == "new" else NOW) + timedelta(seconds=10 + index)
        monkeypatch.setattr(collector, "datetime", SimpleNamespace(now=lambda tz: sampled_at.replace(tzinfo=UTC)))
        runtime.add_online_listener(online)
        runtime.add_finalize_listener(finalized)
        runtime.add_finalize_listener(archive.ClipArchiveSyncWorker().on_stream_finalized)
        try:
            await runtime.bootstrap(42)
            if index == 0:
                original = runtime.active_session["stream_db_id"]
                # The database must ignore a repeated sample with the same timestamp.
                await runtime.capture_runtime_sample(stream_snapshot=first)
                assert runtime.active_session["samples_count"] == 1
            elif restart == "same":
                assert runtime.active_session["stream_db_id"] == original
                assert runtime.active_session["category_name"] == "Game"
            elif restart == "new":
                assert runtime.active_session["stream_db_id"] != original
            else:
                assert runtime.active_session is None
            runtime.logger.exception.assert_not_called()
        finally:
            await runtime.stop()
    assert online.await_count == (1 if restart == "offline" else 2)
    assert finalized.await_count == (0 if restart == "same" else 1)
    jobs = (await pg_session.scalars(select(ClipSyncJob.stream_id))).all()
    assert jobs == ([] if restart == "same" else [original])
    samples = (await pg_session.scalars(select(StreamRuntimeSample).order_by(StreamRuntimeSample.id))).all()
    assert [row.viewers for row in samples] == {"same": [101, 101], "offline": [101], "new": [101, 201]}[restart]
    assert all(row.followers == 500 for row in samples)


@pytest.mark.parametrize("live", [True, False])
async def test_failed_metrics_maintenance_retries_after_backoff(live, monkeypatch):
    worker = archive.ClipArchiveSyncWorker()
    refresh = worker._refresh_live_metrics if live else worker._refresh_important_metrics
    purge = sync_clips.purge_deleted_clips
    purge.side_effect = [TimeoutError(), 0]
    with pytest.raises(TimeoutError):
        await refresh()
    await refresh()
    assert purge.await_count == 1
    monkeypatch.setattr(archive, "_now", lambda: NOW + timedelta(minutes=15))
    await refresh()
    assert purge.await_count == 2
