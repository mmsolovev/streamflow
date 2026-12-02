"""Recommendations: summary, limits, права и delete-сценарии на fake-сессии."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import recommendations_service as recs
from services import twitch_ban_service


class FakeResult:
    def __init__(self, *, first=None, rows=(), scalar=None):
        self._first = first
        self._rows = list(rows)
        self._scalar = scalar

    def first(self):
        return self._first

    def all(self):
        return self._rows

    def scalar_one_or_none(self):
        return self._scalar


class FakeSession:
    def __init__(self, results=()):
        self.results = iter(results)
        self.commits = 0
        self.flushes = 0
        self.deleted = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def execute(self, _stmt):
        return next(self.results)

    async def commit(self):
        self.commits += 1

    async def flush(self):
        self.flushes += 1

    async def delete(self, obj):
        self.deleted.append(obj)


def _summary_game():
    return SimpleNamespace(id=5, name="Game")


@pytest.mark.asyncio
async def test_build_recommendation_summary_statuses(monkeypatch):
    game = _summary_game()
    future = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=2)
    meta = SimpleNamespace(release_date=future, steam_url="steam", igdb_score=88)
    monkeypatch.setattr(recs, "_get_game_recommenders", AsyncMock(return_value=["a"]))
    monkeypatch.setattr(recs, "_get_recommenders_count", AsyncMock(return_value=1))
    monkeypatch.setattr(recs, "_get_igdb_metadata", AsyncMock(return_value=meta))
    monkeypatch.setattr(recs, "get_game_cover_url", AsyncMock(return_value="cover"))
    monkeypatch.setattr(recs, "_check_if_streamed", AsyncMock(return_value=False))

    upcoming = await recs.build_recommendation_summary(object(), game)
    assert upcoming.status == recs.STATUS_UPCOMING
    assert upcoming.release_date == future
    assert upcoming.steam_url == "steam"
    assert upcoming.igdb_score == 88
    assert upcoming.cover_url == "cover"

    monkeypatch.setattr(recs, "_check_if_streamed", AsyncMock(return_value=True))
    streamed = await recs.build_recommendation_summary(object(), game)
    assert streamed.status == recs.STATUS_STREAMED

    monkeypatch.setattr(recs, "_get_igdb_metadata", AsyncMock(return_value=None))
    monkeypatch.setattr(recs, "_check_if_streamed", AsyncMock(return_value=False))
    released = await recs.build_recommendation_summary(object(), game)
    assert released.status == recs.STATUS_RELEASED
    assert released.release_date is None


@pytest.mark.asyncio
async def test_recommendation_role_helpers(monkeypatch):
    async def actor(login):
        role = recs.Role.EDITOR if login == "editor" else recs.Role.USER
        return SimpleNamespace(
            role=role,
            can_command=lambda cap, role=role: (
                role is recs.Role.EDITOR and cap is recs.Capability.ADMIN_COMMANDS
            ),
        )

    monkeypatch.setattr(recs, "resolve_actor", actor)
    assert await recs._user_is_privileged("editor")
    assert not await recs._user_is_privileged("viewer")
    assert await recs._user_is_admin("editor")
    assert await recs.can_recommend_as_streamer("editor")
    assert not await recs.can_recommend_as_streamer("viewer")


@pytest.mark.asyncio
async def test_user_is_banned_only_checks_regular_users(monkeypatch):
    actor = SimpleNamespace(
        role=recs.Role.USER,
        user_id=5,
        twitch_user_id="123",
    )
    monkeypatch.setattr(recs, "resolve_actor", AsyncMock(return_value=actor))
    sync = AsyncMock(return_value=SimpleNamespace(twitch_banned=True))
    monkeypatch.setattr(twitch_ban_service, "sync_user_twitch_ban", sync)

    assert await recs._user_is_banned("viewer")
    sync.assert_awaited_once_with(5, "123", force=False)

    privileged = SimpleNamespace(
        role=recs.Role.EDITOR, user_id=5, twitch_user_id="123"
    )
    monkeypatch.setattr(recs, "resolve_actor", AsyncMock(return_value=privileged))
    assert not await recs._user_is_banned("editor")


@pytest.mark.asyncio
async def test_enforce_user_limit_privileged_below_and_reached(monkeypatch):
    monkeypatch.setattr(recs, "RECOMMENDATIONS_LIMIT", 2)
    monkeypatch.setattr(recs, "_user_is_privileged", AsyncMock(return_value=True))
    assert await recs._enforce_user_limit(object(), "editor") is None

    monkeypatch.setattr(recs, "_user_is_privileged", AsyncMock(return_value=False))
    monkeypatch.setattr(
        recs, "_db_load_user_recommendations", AsyncMock(return_value=[])
    )
    assert await recs._enforce_user_limit(object(), "viewer") is None

    votes = [
        {"name": "Old", "user_id": 5, "game_id": 1},
        {"name": "New", "user_id": 5, "game_id": 2},
    ]
    remove = AsyncMock()
    monkeypatch.setattr(recs, "_db_load_user_recommendations", AsyncMock(return_value=votes))
    monkeypatch.setattr(recs, "_db_remove_recommendation", remove)

    assert await recs._enforce_user_limit(object(), "viewer") == "Old"
    remove.assert_awaited_once()


@pytest.mark.asyncio
async def test_delete_own_last_recommendation_branches(monkeypatch):
    monkeypatch.setattr(recs, "_user_is_banned", AsyncMock(return_value=True))
    result = await recs.delete_own_last_recommendation("viewer")
    assert result.outcome == "deleted"

    monkeypatch.setattr(recs, "_user_is_banned", AsyncMock(return_value=False))
    db = FakeSession([FakeResult(scalar=None)])
    monkeypatch.setattr(recs, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(recs, "_get_user", AsyncMock(return_value=None))
    result = await recs.delete_own_last_recommendation("viewer")
    assert result.outcome == "not_found"

    db = FakeSession([FakeResult(first=None)])
    monkeypatch.setattr(recs, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(recs, "_get_user", AsyncMock(return_value=SimpleNamespace(id=5)))
    result = await recs.delete_own_last_recommendation("viewer")
    assert result.outcome == "not_found"

    row = SimpleNamespace(
        Game=SimpleNamespace(name="Game"),
        game_recommendations=SimpleNamespace(user_id=5, game_id=1),
    )
    db = FakeSession([FakeResult(first=row)])
    monkeypatch.setattr(recs, "AsyncSessionLocal", lambda: db)
    remove = AsyncMock()
    monkeypatch.setattr(recs, "_db_remove_recommendation", remove)
    result = await recs.delete_own_last_recommendation("viewer")
    assert result.outcome == "deleted"
    assert "Game" in result.message
    assert db.commits == 1
    remove.assert_awaited_once_with(db, 5, 1)


@pytest.mark.asyncio
async def test_delete_own_recommendation_by_title_branches(monkeypatch):
    result = await recs.delete_own_recommendation_by_title("  ", "viewer")
    assert result.outcome == "invalid"

    monkeypatch.setattr(recs, "_user_is_banned", AsyncMock(return_value=True))
    result = await recs.delete_own_recommendation_by_title("Hades", "viewer")
    assert result.outcome == "deleted"

    monkeypatch.setattr(recs, "_user_is_banned", AsyncMock(return_value=False))
    db = FakeSession([FakeResult()])
    monkeypatch.setattr(recs, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(recs, "_db_find_game_by_query", AsyncMock(return_value=None))
    result = await recs.delete_own_recommendation_by_title("Hades", "viewer")
    assert result.outcome == "not_found"

    game = SimpleNamespace(id=1, name="Hades")
    db = FakeSession([FakeResult()])
    monkeypatch.setattr(recs, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(recs, "_db_find_game_by_query", AsyncMock(return_value=game))
    monkeypatch.setattr(recs, "_db_find_user_recommendation", AsyncMock(return_value=None))
    result = await recs.delete_own_recommendation_by_title("Hades", "viewer")
    assert result.outcome == "not_found"

    db = FakeSession([FakeResult()])
    monkeypatch.setattr(recs, "AsyncSessionLocal", lambda: db)
    remove = AsyncMock()
    monkeypatch.setattr(recs, "_db_find_user_recommendation", AsyncMock(return_value={"user_id": 5, "game_id": 1}))
    monkeypatch.setattr(recs, "_db_remove_recommendation", remove)
    result = await recs.delete_own_recommendation_by_title("Hades", "viewer")
    assert result.outcome == "deleted"
    assert db.commits == 1
    remove.assert_awaited_once()


@pytest.mark.asyncio
async def test_admin_delete_recommendations_permission_and_validation(monkeypatch):
    monkeypatch.setattr(recs, "_user_is_admin", AsyncMock(return_value=False))
    result = await recs.admin_delete_recommendations("target", "Game", "actor")
    assert result.outcome == "forbidden"

    monkeypatch.setattr(recs, "_user_is_admin", AsyncMock(return_value=True))
    monkeypatch.setattr(recs, "_user_is_banned", AsyncMock(return_value=True))
    result = await recs.admin_delete_recommendations("target", "Game", "actor")
    assert result.outcome == "deleted"

    monkeypatch.setattr(recs, "_user_is_banned", AsyncMock(return_value=False))
    result = await recs.admin_delete_recommendations("  ", None, "actor")
    assert result.outcome == "invalid"

    db = FakeSession([FakeResult()])
    monkeypatch.setattr(recs, "AsyncSessionLocal", lambda: db)
    result = await recs.admin_delete_recommendations("*", None, "actor")
    assert result.outcome == "invalid"


@pytest.mark.asyncio
async def test_admin_delete_all_for_game_branches(monkeypatch):
    monkeypatch.setattr(recs, "_user_is_admin", AsyncMock(return_value=True))
    monkeypatch.setattr(recs, "_user_is_banned", AsyncMock(return_value=False))
    db = FakeSession([FakeResult()])
    monkeypatch.setattr(recs, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(recs, "_db_find_game_by_query", AsyncMock(return_value=None))
    result = await recs.admin_delete_recommendations("*", "Game", "actor")
    assert result.outcome == "not_found"

    game = SimpleNamespace(id=1, name="Game")
    db = FakeSession([FakeResult()])
    monkeypatch.setattr(recs, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(recs, "_db_find_game_by_query", AsyncMock(return_value=game))
    monkeypatch.setattr(recs, "_get_recommenders_count", AsyncMock(return_value=3))
    result = await recs.admin_delete_recommendations("*", "Game", "actor")
    assert result.outcome == "deleted"
    assert "3" in result.message
    assert db.deleted == [game]
    assert db.commits == 1


@pytest.mark.asyncio
async def test_admin_delete_all_votes_for_user_branches(monkeypatch):
    monkeypatch.setattr(recs, "_user_is_admin", AsyncMock(return_value=True))
    monkeypatch.setattr(recs, "_user_is_banned", AsyncMock(return_value=False))
    db = FakeSession([FakeResult()])
    monkeypatch.setattr(recs, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(recs, "_get_user", AsyncMock(return_value=None))
    result = await recs.admin_delete_recommendations("target", None, "actor")
    assert result.outcome == "not_found"

    db = FakeSession([FakeResult()])
    monkeypatch.setattr(recs, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(recs, "_get_user", AsyncMock(return_value=SimpleNamespace(id=5)))
    monkeypatch.setattr(recs, "_db_load_user_recommendations", AsyncMock(return_value=[]))
    result = await recs.admin_delete_recommendations("target", None, "actor")
    assert result.outcome == "not_found"

    votes = [
        {"name": "A", "user_id": 5, "game_id": 1},
        {"name": "B", "user_id": 5, "game_id": 2},
    ]
    db = FakeSession([FakeResult()])
    monkeypatch.setattr(recs, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(recs, "_db_load_user_recommendations", AsyncMock(return_value=votes))
    remove = AsyncMock()
    monkeypatch.setattr(recs, "_db_remove_recommendation", remove)
    result = await recs.admin_delete_recommendations("target", None, "actor")
    assert result.outcome == "deleted"
    assert "2" in result.message
    assert remove.await_count == 2
    assert db.commits == 1


@pytest.mark.asyncio
async def test_admin_delete_single_recommendation_branches(monkeypatch):
    monkeypatch.setattr(recs, "_user_is_admin", AsyncMock(return_value=True))
    monkeypatch.setattr(recs, "_user_is_banned", AsyncMock(return_value=False))
    db = FakeSession([FakeResult()])
    monkeypatch.setattr(recs, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(recs, "_db_find_game_by_query", AsyncMock(return_value=None))
    result = await recs.admin_delete_recommendations("target", "Game", "actor")
    assert result.outcome == "not_found"

    game = SimpleNamespace(id=1, name="Game")
    db = FakeSession([FakeResult()])
    monkeypatch.setattr(recs, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(recs, "_db_find_game_by_query", AsyncMock(return_value=game))
    monkeypatch.setattr(recs, "_db_find_user_recommendation", AsyncMock(return_value=None))
    result = await recs.admin_delete_recommendations("target", "Game", "actor")
    assert result.outcome == "not_found"

    db = FakeSession([FakeResult()])
    monkeypatch.setattr(recs, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(
        recs,
        "_db_find_user_recommendation",
        AsyncMock(return_value={"user_id": 5, "game_id": 1}),
    )
    remove = AsyncMock()
    monkeypatch.setattr(recs, "_db_remove_recommendation", remove)
    result = await recs.admin_delete_recommendations("target", "Game", "actor")
    assert result.outcome == "deleted"
    assert db.commits == 1
    remove.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_user_normalizes_and_handles_empty(monkeypatch):
    assert await recs._get_user(object(), "") is None
    find = AsyncMock(return_value="user")
    monkeypatch.setattr(recs, "find_user_by_login", find)
    assert await recs._get_user(object(), "  VIEWER ") == "user"
    find.assert_awaited_once()
