"""Дополнительные ветки authz/chat-log-worker/deferred без внешних вызовов."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import config.settings as settings
from services import authz_service, chat_log_service, deferred_service


def test_loaded_profile_and_invalidate_actor_cache(monkeypatch):
    profile = SimpleNamespace(login="viewer", display_name="Viewer")
    user = SimpleNamespace(current_profile=profile)

    monkeypatch.setattr(
        authz_service,
        "sa_inspect",
        lambda _user: SimpleNamespace(unloaded={"profiles"}),
    )
    assert authz_service._loaded_current_profile(user) is None

    monkeypatch.setattr(
        authz_service,
        "sa_inspect",
        lambda _user: SimpleNamespace(unloaded=set()),
    )
    assert authz_service._loaded_current_profile(user) is profile

    def boom(_user):
        raise authz_service.NoInspectionAvailable()

    monkeypatch.setattr(authz_service, "sa_inspect", boom)
    assert authz_service._loaded_current_profile(user) is profile

    authz_service._actor_cache["id:1"] = (0, None)
    authz_service.invalidate_actor_cache()
    assert authz_service._actor_cache == {}


@pytest.mark.asyncio
async def test_get_actor_loads_restrictions(monkeypatch):
    user = SimpleNamespace(
        id=1,
        role="editor",
        twitch_user_id="123",
        current_profile=SimpleNamespace(login="viewer", display_name="Viewer"),
    )
    restrictions = SimpleNamespace(twitch_banned=True)
    load = AsyncMock(return_value=restrictions)
    monkeypatch.setattr(authz_service, "load_restrictions", load)

    actor = await authz_service.get_actor(object(), user)

    load.assert_awaited_once()
    assert actor.role is authz_service.Role.EDITOR
    assert actor.restrictions is restrictions
    assert actor.login == "viewer"


@pytest.mark.asyncio
async def test_chat_log_worker_flushes_and_stops(monkeypatch):
    monkeypatch.setattr(settings, "CHAT_LOG_ENABLED", True)
    monkeypatch.setattr(settings, "CHAT_LOG_BATCH_SIZE", 1)
    monkeypatch.setattr(settings, "CHAT_LOG_FLUSH_SECONDS", 0.1)
    service = chat_log_service.ChatLogService()
    flushed = asyncio.Event()
    batches = []

    async def flush(batch):
        batches.append(batch)
        flushed.set()

    service._flush = flush

    await service.start()
    service._put(
        chat_log_service.ChatEvent(
            kind="message",
            login="viewer",
            display_name="Viewer",
            twitch_user_id="1",
            created_at=__import__("datetime").datetime(2026, 12, 1),
            message="hi",
            twitch_message_id="m1",
        )
    )
    await asyncio.wait_for(flushed.wait(), timeout=1)
    await service.stop()

    assert len(batches) == 1
    assert batches[0][0].message == "hi"


@pytest.mark.asyncio
async def test_chat_log_worker_drains_queue_on_stop(monkeypatch):
    monkeypatch.setattr(settings, "CHAT_LOG_BATCH_SIZE", 10)
    monkeypatch.setattr(settings, "CHAT_LOG_FLUSH_SECONDS", 0.1)
    service = chat_log_service.ChatLogService()
    service._stopping = True
    batches = []

    async def flush(batch):
        batches.append(batch)

    service._flush = flush
    service._put(
        chat_log_service.ChatEvent(
            kind="message",
            login="viewer",
            display_name="Viewer",
            twitch_user_id="1",
            created_at=__import__("datetime").datetime(2026, 12, 1),
            message="hi",
            twitch_message_id="m1",
        )
    )

    await service._run()

    assert len(batches) == 1


@pytest.mark.asyncio
async def test_deferred_scheduler_debounce_and_exception(monkeypatch):
    monkeypatch.setattr(deferred_service.settings, "DATA_SYNC_SHEETS_ENABLED", False)
    scheduler = deferred_service.RecommendationSheetsSyncScheduler(debounce_seconds=0.02)
    recs_sync = AsyncMock(side_effect=RuntimeError("sheets"))
    releases_sync = AsyncMock(return_value=True)
    monkeypatch.setattr(deferred_service, "sync_recommendations_safe", recs_sync)
    monkeypatch.setattr(deferred_service, "sync_releases_safe", releases_sync)

    await scheduler.schedule_sync("first")
    await asyncio.sleep(0.005)
    await scheduler.schedule_sync("second")
    await asyncio.wait_for(scheduler._task, timeout=1)

    releases_sync.assert_awaited_once()
    recs_sync.assert_awaited_once()
    assert scheduler._task is None
