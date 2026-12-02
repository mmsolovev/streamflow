from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from backend.deps import get_current_user, get_streamer_id
from backend.routers import (
    bot_commands as bot_commands_router,
    games as games_router,
    recommendations as recommendations_router,
    streams as streams_router,
    users as users_router,
)
from backend.schemas.recommendation import RecommendationAddBody
from backend.schemas.stream import StreamParticipantAddIn
from services.authz_service import Actor, Role


class FakeResult:
    def __init__(self, *, scalar=None, rows=()):
        self.scalar = scalar
        self.rows = list(rows)

    def scalar_one_or_none(self):
        return self.scalar

    def all(self):
        return self.rows


class FakeSession:
    def __init__(self, results=()):
        self.results = iter(results)
        self.statements = []
        self.added = []
        self.committed = False

    async def execute(self, statement):
        self.statements.append(statement)
        return next(self.results)

    def add(self, item):
        self.added.append(item)

    async def flush(self):
        pass

    async def commit(self):
        self.committed = True


def _game_item(**overrides):
    item = {
        "id": 1,
        "name": "Hades",
        "rank": 1,
        "streams_count": 2,
        "duration_minutes": 90,
        "last_stream": None,
        "last_stream_id": None,
        "hltb_all_styles": 20,
        "steam_url": None,
        "cover_url": None,
        "liked": False,
        "completed": False,
        "tags": "",
        "review_links": [],
    }
    item.update(overrides)
    return item


@pytest.mark.asyncio
async def test_get_streamer_id_delegates_to_primary_streamer_resolver(monkeypatch):
    from backend import deps

    resolve = AsyncMock(return_value=42)
    monkeypatch.setattr(deps, "resolve_primary_streamer_id", resolve)
    session = object()

    assert await get_streamer_id(session) == 42
    resolve.assert_awaited_once_with(session)


@pytest.mark.asyncio
async def test_get_current_user_delegates_to_session_resolver(monkeypatch):
    from backend import deps

    user = SimpleNamespace(id=8)
    resolve = AsyncMock(return_value=user)
    monkeypatch.setattr(deps, "_resolve_user", resolve)
    session, request = object(), object()

    assert await get_current_user(session, request) is user
    resolve.assert_awaited_once_with(session, request)


@pytest.mark.asyncio
async def test_current_stream_games_attaches_game_view_only_when_available(monkeypatch):
    values = [
        {
            "key": "game:1",
            "stream_id": 4,
            "game_id": 1,
            "name": "Hades",
            "duration_minutes": 30,
            "is_live": True,
            "started_at": datetime(2026, 8, 1),
            "first_played_at": datetime(2026, 8, 1),
        },
        {
            "key": "name:unknown",
            "stream_id": 4,
            "game_id": None,
            "name": "Unknown",
            "duration_minutes": 10,
            "is_live": True,
            "started_at": datetime(2026, 8, 1),
            "first_played_at": datetime(2026, 8, 1),
        },
    ]
    monkeypatch.setattr(games_router.repo, "list_current_stream_games", AsyncMock(return_value=values))
    views = {1: _game_item()}
    get_views = AsyncMock(return_value=views)
    monkeypatch.setattr(games_router.repo, "get_game_list_views", get_views)

    result = await games_router.list_current_stream_games(object(), streamer_id=3)

    get_views.assert_awaited_once()
    assert get_views.await_args.kwargs["game_ids"] == [1]
    assert result[0].game.name == "Hades"
    assert result[1].game is None


@pytest.mark.asyncio
async def test_stream_router_maps_not_found_and_participant_failures(monkeypatch):
    monkeypatch.setattr(streams_router.repo, "get_stream", AsyncMock(return_value=None))
    with pytest.raises(HTTPException) as missing_stream:
        await streams_router.get_stream(404, object())
    assert missing_stream.value.status_code == 404

    monkeypatch.setattr(streams_router.repo, "add_stream_participant", AsyncMock(return_value=None))
    with pytest.raises(HTTPException) as missing_participant:
        await streams_router.add_stream_participant(
            4, StreamParticipantAddIn(user_login="missing"), object(), object()
        )
    assert missing_participant.value.status_code == 404

    monkeypatch.setattr(streams_router.repo, "remove_stream_participant", AsyncMock(return_value=False))
    with pytest.raises(HTTPException) as missing_link:
        await streams_router.delete_stream_participant(4, 9, object(), object())
    assert missing_link.value.status_code == 404


@pytest.mark.asyncio
async def test_stream_router_returns_none_for_no_current_stream(monkeypatch):
    monkeypatch.setattr(streams_router.repo, "get_current_stream", AsyncMock(return_value=None))

    assert await streams_router.get_current_stream(object()) is None


@pytest.mark.asyncio
async def test_users_search_normalizes_query_and_falls_back_to_login():
    session = FakeSession(
        [
            FakeResult(scalar=2),
            FakeResult(rows=[("alpha", "Alpha"), ("beta", None)]),
        ]
    )

    result = await users_router.search_users(session, q="  ALP  ", limit=5, offset=3)

    assert result.total == 2
    assert result.items[0].display_name == "Alpha"
    assert result.items[1].display_name == "beta"
    assert result.limit == 5 and result.offset == 3
    assert "%alp%" in str(session.statements[0].compile().params)
    assert len(session.statements) == 2


@pytest.mark.asyncio
async def test_bot_command_detail_returns_structured_404(monkeypatch):
    monkeypatch.setattr(
        bot_commands_router.repo,
        "get_bot_command_detail",
        AsyncMock(return_value=None),
    )

    with pytest.raises(HTTPException) as exc_info:
        await bot_commands_router.get_bot_command_detail("hidden", object(), None)

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail["code"] == "not_found"


@pytest.mark.asyncio
async def test_bot_command_creation_rejects_duplicate_name():
    existing = SimpleNamespace(id=1)
    session = FakeSession([FakeResult(scalar=existing)])

    with pytest.raises(HTTPException) as exc_info:
        await bot_commands_router.create_bot_command(
            SimpleNamespace(
                name="games",
                description="Games",
                details=None,
                examples=[],
                access_level="user",
                bot_name="self",
            ),
            session,
            object(),
        )

    assert exc_info.value.status_code == 409
    assert session.added == []
    assert session.committed is False


@pytest.mark.asyncio
async def test_bot_command_creation_persists_visible_active_command():
    class Session(FakeSession):
        async def flush(self):
            self.added[-1].id = 21

    session = Session([FakeResult(scalar=None)])
    result = await bot_commands_router.create_bot_command(
        SimpleNamespace(
            name="custom",
            description="Custom help",
            details="Details",
            examples=["!custom"],
            access_level="editor",
            bot_name="self",
        ),
        session,
        object(),
    )

    assert result.id == 21
    assert result.is_active is True
    assert result.is_visible is True
    assert result.access_level == "editor"
    assert session.committed is True


@pytest.mark.asyncio
async def test_bot_command_detail_route_serializes_repository_result(monkeypatch):
    item = {
        "id": 5,
        "name": "hltb",
        "description": "HowLongToBeat",
        "details": "Long description",
        "examples": ["!hltb Hades"],
        "aliases": [],
        "bot_name": "self",
        "access_level": "user",
        "is_visible": True,
        "is_active": True,
        "usage_count": 10,
        "usage_last_30_days": 4,
        "unique_users": 3,
        "last_used_at": datetime(2026, 12, 1),
        "usage_by_month": [{"month": "2026-11", "count": 6}],
    }
    monkeypatch.setattr(
        bot_commands_router.repo,
        "get_bot_command_detail",
        AsyncMock(return_value=item),
    )

    result = await bot_commands_router.get_bot_command_detail("hltb", object(), None)

    assert result.name == "hltb"
    assert result.usage_count == 10
    assert result.usage_by_month[0].count == 6


@pytest.mark.asyncio
async def test_bot_command_update_changes_requested_visibility_and_activity():
    command = SimpleNamespace(
        id=7,
        name="games",
        description="Games",
        bot_name="self",
        is_visible=True,
        is_active=True,
        access_level="user",
        usage_count=3,
    )

    class Session:
        async def get(self, _model, _id):
            return command

        async def commit(self):
            self.committed = True

    session = Session()
    result = await bot_commands_router.update_bot_command_state(
        7, SimpleNamespace(is_visible=False, is_active=False), session, object()
    )

    assert result.is_visible is False
    assert result.is_active is False
    assert result.usage_count == 3
    assert session.committed


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("outcome", "status_code"),
    [
        ("forbidden", 403),
        ("already_streamed", 409),
        ("not_found", 404),
        ("invalid", 422),
    ],
)
async def test_add_recommendation_maps_domain_errors(monkeypatch, outcome, status_code):
    from services import recommendations_service

    actor = Actor(user_id=2, role=Role.USER)
    user = SimpleNamespace(
        id=2,
        current_profile=SimpleNamespace(login="viewer", display_name="Viewer"),
    )
    result = SimpleNamespace(
        outcome=outcome,
        message="domain error",
        recommendation=None,
    )
    monkeypatch.setattr(recommendations_service, "recommend_game", AsyncMock(return_value=result))

    with pytest.raises(HTTPException) as exc_info:
        await recommendations_router.add_recommendation(
            RecommendationAddBody(query="Hades"), user, actor
        )

    assert exc_info.value.status_code == status_code


@pytest.mark.asyncio
async def test_add_recommendation_forbids_recommending_as_another_user():
    user = SimpleNamespace(
        id=2,
        current_profile=SimpleNamespace(login="viewer", display_name="Viewer"),
    )
    actor = Actor(user_id=2, role=Role.USER)

    with pytest.raises(HTTPException) as exc_info:
        await recommendations_router.add_recommendation(
            RecommendationAddBody(query="Hades", user_login="other"), user, actor
        )

    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
async def test_delete_recommendation_returns_404_for_missing_recommendation(monkeypatch):
    monkeypatch.setattr(
        recommendations_router,
        "find_user_recommendation",
        AsyncMock(return_value=None),
    )
    user = SimpleNamespace(
        id=2,
        current_profile=SimpleNamespace(login="viewer", display_name="Viewer"),
    )
    actor = Actor(user_id=2, role=Role.USER)

    with pytest.raises(HTTPException) as exc_info:
        await recommendations_router.delete_recommendation(
            99, object(), user, actor, user_login=None
        )

    assert exc_info.value.status_code == 404
