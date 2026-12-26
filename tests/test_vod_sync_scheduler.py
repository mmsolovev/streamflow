"""Offline checks of Twitch archive scheduling and cancellation."""
import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import recording_archive_sync_service as recordings


@pytest.fixture
def sync_vods(monkeypatch):
    sync = AsyncMock(return_value=True)
    monkeypatch.setitem(sys.modules, "pipeline.orchestrator.sync_vods", SimpleNamespace(run=sync))
    return sync


@pytest.mark.parametrize("first_result", [False, TimeoutError()])
async def test_failed_sync_waits_five_minutes_then_resumes_normal_schedule(
    monkeypatch, sync_vods, first_result
):
    worker = recordings.RecordingArchiveSyncWorker(interval_seconds=600)
    monkeypatch.setattr(worker, "_is_stream_live", AsyncMock(return_value=False))
    sync_vods.side_effect = [first_result, True, True]
    calls = []
    now = 0

    async def tick(seconds):
        nonlocal now
        assert seconds == 60
        calls.append(sync_vods.await_count)
        now += seconds
        if now > 900:
            worker._stopping = True

    monkeypatch.setattr(recordings, "time", SimpleNamespace(monotonic=lambda: now))
    monkeypatch.setattr(recordings, "asyncio", SimpleNamespace(sleep=tick, CancelledError=asyncio.CancelledError))
    await worker._run()
    # At 0s the first attempt fails. Retry at 300s, regular run at 900s.
    assert calls == [1] * 5 + [2] * 10 + [3]


async def test_live_and_archive_intervals_follow_current_stream_state(monkeypatch, sync_vods):
    worker = recordings.RecordingArchiveSyncWorker(interval_seconds=1, live_interval_seconds=1)
    assert (worker.interval_seconds, worker.live_interval_seconds) == (300, 900)
    now = 0
    starts = []

    async def sync():
        starts.append(now)
        return True

    async def tick(seconds):
        nonlocal now
        now += seconds
        if now > 1200:
            worker._stopping = True

    sync_vods.side_effect = sync
    monkeypatch.setattr(worker, "_is_stream_live", AsyncMock(side_effect=lambda: now < 1200))
    monkeypatch.setattr(recordings, "time", SimpleNamespace(monotonic=lambda: now))
    monkeypatch.setattr(recordings, "asyncio", SimpleNamespace(sleep=tick, CancelledError=asyncio.CancelledError))
    await worker._run()
    assert starts == [0, 900, 1200]


async def test_start_is_idempotent_and_stop_cancels_inflight_sync(monkeypatch, sync_vods):
    worker = recordings.RecordingArchiveSyncWorker()
    entered = asyncio.Event()
    cancelled = asyncio.Event()

    async def sync():
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    sync_vods.side_effect = sync
    monkeypatch.setattr(worker, "_is_stream_live", AsyncMock(return_value=True))
    await worker.start()
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        await worker.start()
        await asyncio.sleep(0)
        sync_vods.assert_awaited_once()
    finally:
        await worker.stop()
    assert cancelled.is_set()
    await worker.stop()
