"""Изолированные тесты реестра команд, usage-сервиса и отложенной синхронизации."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import command_registry, command_usage_service, deferred_service


@pytest.fixture
def registry_state(monkeypatch):
    monkeypatch.setattr(command_registry, "COMMANDS_INFO", {})
    monkeypatch.setattr(command_registry, "COMMAND_ALIASES", {})
    yield command_registry


def test_register_command_normalizes_access_and_maps_aliases(registry_state):
    registry_state.register_command(
        "тест",
        "  Описание  ",
        access=" MOD ",
        aliases=["t", "тест2"],
    )
    info = registry_state.get_command("t")

    assert info == {
        "description": "Описание",
        "access": "admin",
        "details": "Описание",
        "examples": [],
        "aliases": ["t", "тест2"],
    }
    assert registry_state.get_command("тест2") is info
    assert registry_state.get_command("неизвестная") is None
    assert registry_state.get_commands()["тест"] is info


def test_register_command_uses_page_metadata_and_default_access(registry_state):
    registry_state.register_command("игры", "Коротко", aliases=[])

    info = registry_state.get_command("игры")
    assert info["access"] == "user"
    assert info["details"].startswith("Показывает статистику игры")
    assert "!игры Elden Ring" in info["examples"]


class FakeResult:
    def __init__(self, scalar=None, rows=()):
        self.scalar_value = scalar
        self.rows = list(rows)

    def scalar_one_or_none(self):
        return self.scalar_value

    def scalars(self):
        return self

    def all(self):
        return self.rows


class FakeSession:
    def __init__(self, results=()):
        self.results = iter(results)
        self.added = []
        self.commits = 0
        self.flushes = 0

    async def execute(self, _stmt):
        return next(self.results)

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        self.flushes += 1

    async def commit(self):
        self.commits += 1


@pytest.mark.asyncio
async def test_ensure_bot_commands_creates_and_updates_rows(monkeypatch):
    existing = SimpleNamespace(
        name="старая",
        description="old",
        details="old",
        examples=[],
        access_level="user",
        bot_name="other",
        id=2,
    )
    monkeypatch.setattr(
        command_usage_service,
        "COMMANDS_INFO",
        {
            "новая": {
                "description": "new",
                "details": "details",
                "examples": ["!новая"],
                "access": "editor",
                "aliases": ["н"],
            },
            "старая": {
                "description": "updated",
                "details": "new details",
                "examples": ["!старая"],
                "access": "admin",
                "aliases": [],
            },
        },
    )
    db = FakeSession(
        [
            FakeResult(scalar=None),
            FakeResult(scalar=None),
            FakeResult(scalar=existing),
        ]
    )

    await command_usage_service.ensure_bot_commands(db)

    created = next(item for item in db.added if item.name == "новая")
    alias = next(item for item in db.added if getattr(item, "alias", None) == "н")
    assert created.description == "new"
    assert created.access_level == "editor"
    assert created.examples == ["!новая"]
    assert alias.command_id == created.id
    assert existing.description == "updated"
    assert existing.details == "new details"
    assert existing.access_level == "admin"
    assert existing.bot_name == "self"
    assert db.commits == 1


@pytest.mark.asyncio
async def test_log_command_usage_skips_unknown_command_and_writes_known():
    db = FakeSession([FakeResult(scalar=None), FakeResult(scalar=SimpleNamespace(id=9))])
    user = SimpleNamespace(id=1)
    streamer = SimpleNamespace(id=2)

    await command_usage_service.log_command_usage(db, user, streamer, "нет")

    assert db.added == []

    await command_usage_service.log_command_usage(
        db,
        user,
        streamer,
        "есть",
        stream_id=7,
        invoked_name="е",
        twitch_message_id="msg-1",
        created_at="2026-12-01T10:00:00",
    )

    log = db.added[0]
    assert log.user_id == 1
    assert log.streamer_id == 2
    assert log.command_id == 9
    assert log.stream_id == 7
    assert log.invoked_name == "е"
    assert log.twitch_message_id == "msg-1"
    assert log.created_at == "2026-12-01T10:00:00"


@pytest.mark.asyncio
async def test_recommendation_sync_scheduler_batches_pending_reason(monkeypatch):
    monkeypatch.setattr(deferred_service.settings, "DATA_SYNC_SHEETS_ENABLED", False)
    scheduler = deferred_service.RecommendationSheetsSyncScheduler(debounce_seconds=0)
    started = asyncio.Event()
    release = asyncio.Event()
    calls = []

    async def sync_recommendations():
        calls.append("recommendations")
        started.set()
        await release.wait()

    releases_sync = AsyncMock(return_value=True)
    monkeypatch.setattr(
        deferred_service, "sync_recommendations_safe", sync_recommendations
    )
    monkeypatch.setattr(deferred_service, "sync_releases_safe", releases_sync)

    await scheduler.schedule_sync("первая")
    await started.wait()
    await scheduler.schedule_sync("вторая")
    release.set()
    await asyncio.wait_for(scheduler._task, timeout=1)

    assert calls == ["recommendations", "recommendations"]
    assert releases_sync.await_count == 2
    assert scheduler._task is None
