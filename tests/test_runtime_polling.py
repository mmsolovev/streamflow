import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from runtime import collector


@pytest.fixture
def runtime(monkeypatch):
    monkeypatch.setattr(collector, "get_logger", Mock(return_value=Mock()))
    monkeypatch.setattr(collector, "asyncio", SimpleNamespace(
        sleep=AsyncMock(), CancelledError=asyncio.CancelledError, Lock=asyncio.Lock,
    ))
    monkeypatch.setattr(collector.sampler, "fetch_live_stream_with_refresh", AsyncMock())
    worker = collector.RuntimeStreamCollector(Mock())
    worker.capture_runtime_sample = AsyncMock()
    worker.finalize_active_session = AsyncMock()
    worker.handle_stream_online = AsyncMock()
    return worker


async def test_watchdog_recovers_missed_event(runtime):
    stream = SimpleNamespace(id="new")
    collector.sampler.fetch_live_stream_with_refresh.side_effect = [TimeoutError(), None, stream]
    collector.asyncio.sleep.side_effect = [None, None, None, asyncio.CancelledError()]
    with pytest.raises(asyncio.CancelledError):
        await runtime._watchdog_loop()
    runtime.handle_stream_online.assert_awaited_once_with(None, stream_snapshot=stream)
    runtime.logger.exception.assert_not_called()


async def test_brief_gap_then_replacement_stream(runtime):
    runtime.active_session = {"stream_id": "1"}
    runtime.offline_grace_seconds = 120
    first, second = SimpleNamespace(id="1"), SimpleNamespace(id="2")
    collector.sampler.fetch_live_stream_with_refresh.side_effect = [None, TimeoutError(), first, second]
    await runtime._sampling_loop()
    runtime.logger.exception.assert_not_called()
    runtime.capture_runtime_sample.assert_awaited_once_with(
        stream_snapshot=first, reason="sampling.loop", fetch_live=False,
    )
    runtime.handle_stream_online.assert_awaited_once_with(None, stream_snapshot=second)
    runtime.finalize_active_session.assert_not_awaited()


async def test_polling_finalizes_at_last_sample(runtime):
    last = "2026-02-12T10:00:00+00:00"
    runtime.active_session = {"stream_id": "1", "last_sample_at": last}
    runtime.offline_grace_seconds = 0
    collector.sampler.fetch_live_stream_with_refresh.return_value = None
    await runtime._sampling_loop()
    runtime.finalize_active_session.assert_awaited_once_with(ended_at=last, reason="polling.stream_offline")


async def test_online_listener_and_category_failures_are_isolated(runtime, monkeypatch):
    listener = AsyncMock()
    runtime.add_online_listener(Mock(side_effect=ValueError()))
    runtime.add_online_listener(listener)
    await runtime._notify_online_listeners({"stream_id": "2"})
    listener.assert_awaited_once_with({"stream_id": "2"})
    sync = AsyncMock(side_effect=[TimeoutError(), 123])
    monkeypatch.setattr("services.game_metadata_service.sync_runtime_category", sync)
    for category in (None, "Inside", "Hades"):
        await runtime._sync_runtime_category(category_name=category, category_id="1", source="test")
    assert sync.await_count == 2
    assert runtime.logger.exception.call_count == 2
