from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.dialects import postgresql

from backend.repositories import (
    bot_commands,
    filters,
    games,
    hltb,
    recommendations,
    releases,
    streams,
)
from backend.repositories.list_query import ListQuery, parse_list_query
from services.authz_service import Actor, Role


class FakeResult:
    def __init__(self, rows=(), *, scalar=None, scalar_values=None):
        self.rows = list(rows)
        self.scalar = scalar
        self.scalar_values = list(scalar_values if scalar_values is not None else rows)

    def all(self):
        return self.rows

    def first(self):
        return self.rows[0] if self.rows else None

    def scalars(self):
        return FakeResult(self.scalar_values)

    def unique(self):
        return self

    def scalar_one(self):
        return self.scalar

    def scalar_one_or_none(self):
        return self.scalar

    def one(self):
        return self.scalar


class FakeSession:
    def __init__(self, results):
        self.results = iter(results)
        self.statements = []

    async def execute(self, statement):
        self.statements.append(statement)
        return next(self.results)


def _sql(statement):
    return str(
        statement.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )


def test_list_query_parses_search_filters_sort_and_direction():
    query = parse_list_query(
        search=" Hades ",
        sort="name",
        direction="DESC",
        filters=["tag:action", "rec:Tabula", "participant: Guest ", "steam", ""],
    )

    assert query.search == " Hades "
    assert query.sort == "name"
    assert query.is_desc
    assert query.has("steam")
    assert query.tags == ["action"]
    assert query.recommenders == ["Tabula"]
    assert query.participants == [" Guest "]
    assert parse_list_query(search=None, sort=None, direction=None, filters=None).direction == "asc"


def test_list_query_text_condition_is_case_insensitive_and_empty_safe():
    assert ListQuery(search="  ").text_condition([]) is None
    assert ListQuery(search=" HADES ").text_condition([]) is None

    condition = ListQuery(search=" HADES ").text_condition(
        [games.Game.name, streams.Stream.title]
    )
    compiled = _sql(condition)
    assert "ILIKE" in compiled.upper()
    assert "%hades%" in compiled


def test_filter_conditions_handle_empty_and_normalize_user_inputs():
    assert filters.tag_condition(games.Game.id, []) is None
    assert filters.recommender_condition(games.Game.id, []) is None
    assert filters.stream_participant_condition(streams.Stream.id, [" ", ""]) is None
    assert filters.stream_tag_condition(streams.Stream.id, []) is None

    tag_sql = _sql(filters.tag_condition(games.Game.id, [" Action "]))
    rec_sql = _sql(filters.recommender_condition(games.Game.id, ["Tabula"]))
    participant_sql = _sql(
        filters.stream_participant_condition(streams.Stream.id, [" Guest ", "VIEWER"])
    )
    special_tags_sql = _sql(
        filters.stream_tag_condition(
            streams.Stream.id, ["Общение", "Участники", "IRL", "Action"]
        )
    )

    assert "action" in tag_sql
    assert "tabula" in rec_sql
    assert "guest" in participant_sql and "viewer" in participant_sql
    assert "irl" in special_tags_sql
    assert "EXISTS" in special_tags_sql.upper()


@pytest.mark.asyncio
async def test_filter_options_for_games_normalizes_and_sorts_values():
    session = FakeSession(
        [
            FakeResult(scalar_values=["Action", "Общение", "RPG", None]),
            FakeResult(scalar_values=["PC", "PS5", None]),
            FakeResult(
                rows=[
                    ("someone", "Someone"),
                    ("tabula", None),
                    ("SOMEONE", "Duplicate"),
                    (None, "No login"),
                ]
            ),
        ]
    )

    result = await filters.filter_options_for_games(session, games.select(games.Game.id), exclude_twitch=True)

    assert result == {
        "tags": ["Action", "RPG", "Общение"],
        "platforms": ["pc", "ps5"],
        "recommenders": [
            {"login": "tabula", "label": "Tabula"},
            {"login": "someone", "label": "Someone"},
        ],
    }
    recommenders_sql = _sql(session.statements[2])
    assert "twitch" in recommenders_sql
    assert "!=" in recommenders_sql


def test_recommender_label_special_cases_and_fallback():
    assert filters._recommender_label(" TABULA ", "unused") == "Tabula"
    assert filters._recommender_label("TWITCH", "IGDB") == "Twitch"
    assert filters._recommender_label("user", None) == "user"


@pytest.mark.asyncio
async def test_hltb_list_maps_rows_and_builds_search_sort_pagination_sql():
    row = (1, "Hades", "77", "Hades", 20, 10, 5, 40, None, None, 90)
    session = FakeSession(
        [
            FakeResult(scalar=3),
            FakeResult(scalar=2),
            FakeResult(scalar=1),
            FakeResult(rows=[row]),
        ]
    )

    items, total, total_all, aggregates = await hltb.list_hltb(
        session,
        limit=10,
        offset=5,
        query=ListQuery(search="Hades", sort="story", direction="desc"),
    )

    assert items == [
        {
            "id": 1,
            "name": "Hades",
            "hltb_id": "77",
            "hltb_name": "Hades",
            "all_styles": 20,
            "main_story": 10,
            "main_extra": 5,
            "completionist": 40,
            "coop": None,
            "multiplayer": None,
            "review_score": 90,
        }
    ]
    assert (total, total_all, aggregates) == (1, 3, {"total": 3, "with_time": 2})
    sql = _sql(session.statements[-1])
    assert "ILIKE" in sql.upper()
    assert "hltb_main_story" in sql
    assert "DESC" in sql.upper()
    assert "LIMIT" in sql.upper() and "OFFSET" in sql.upper()


@pytest.mark.asyncio
async def test_games_list_applies_filters_and_maps_flags_and_tags(monkeypatch):
    row = SimpleNamespace(
        id=4,
        name="Hades",
        review_links=[{"title": "review"}],
        rank=2,
        streams_count=5,
        last_stream=datetime(2026, 8, 1),
        last_stream_id=12,
        duration_minutes=120,
        hltb_all_styles=20,
        steam_url="https://store.steampowered.com/app/1",
        cover_url="cover",
    )
    session = FakeSession(
        [
            FakeResult(scalar=8),
            FakeResult(scalar=1),
            FakeResult(rows=[row]),
            FakeResult(scalar=2),
            FakeResult(scalar=1),
        ]
    )
    monkeypatch.setattr(games, "_flags_map", AsyncMock(return_value={4: (True, False)}))
    monkeypatch.setattr(games, "_tags_map", AsyncMock(return_value={4: "PC | Action"}))

    items, total, total_all, aggregates = await games.list_games(
        session,
        streamer_id=2,
        limit=20,
        offset=10,
        query=ListQuery(
            search="Hades",
            sort="hours",
            direction="asc",
            filters=["steam", "review", "liked", "completed", "tag:action"],
        ),
    )

    assert (total, total_all, aggregates) == (1, 8, {"liked": 2, "completed": 1})
    assert items[0]["liked"] is True
    assert items[0]["completed"] is False
    assert items[0]["tags"] == "PC | Action"
    sql = _sql(session.statements[2])
    assert "ILIKE" in sql.upper()
    assert "steam_url" in sql and "review_links" in sql
    assert "liked" in sql and "completed" in sql
    assert "action" in sql
    assert "LIMIT" in _sql(session.statements[2]).upper()


@pytest.mark.asyncio
async def test_streams_list_maps_tags_vods_and_aggregate_counts(monkeypatch):
    game = SimpleNamespace(id=9, name="Just Chatting")
    stream = SimpleNamespace(
        id=7,
        started_at=datetime(2026, 9, 1),
        ended_at=datetime(2026, 9, 1, 2),
        duration_minutes=120,
        title="IRL hangout",
        avg_viewers=10,
        max_viewers=30,
        stream_games=[SimpleNamespace(game=game, game_id=9)],
    )
    session = FakeSession(
        [
            FakeResult(scalar=10),
            FakeResult(scalar=2),
            FakeResult(scalar_values=[stream]),
            FakeResult(scalar=4),
            FakeResult(scalar=600),
        ]
    )
    monkeypatch.setattr(streams, "_participants_map", AsyncMock(return_value={7: [{"login": "guest"}]}))
    monkeypatch.setattr(streams, "_stream_tags_map", AsyncMock(return_value={7: ["Action", "Кооп", "IRL"]}))
    monkeypatch.setattr(streams, "_vods_map", AsyncMock(return_value={7: ["vod1", "vod2"]}))

    items, total, total_all, aggregates = await streams.list_streams(
        session,
        limit=5,
        offset=2,
        date_from=datetime(2026, 8, 31),
        date_to=datetime(2026, 9, 1),
        stream_id=7,
        query=ListQuery(
            search="IRL",
            sort="duration",
            direction="asc",
            filters=["vod", "participant:guest", "tag:irl"],
        ),
    )

    assert (total, total_all, aggregates) == (
        2,
        10,
        {"total": 10, "with_vod": 4, "total_minutes": 600},
    )
    assert items[0]["games"] == ["Just Chatting"]
    assert items[0]["tags"] == ["Action", "Кооп", "IRL"]
    assert items[0]["vod_url"] == "vod1"
    assert items[0]["vod_urls"] == ["vod1", "vod2"]
    sql = _sql(session.statements[2])
    assert "irl" in sql
    assert "EXISTS" in sql.upper()
    assert "LIMIT" in sql.upper() and "OFFSET" in sql.upper()


@pytest.mark.asyncio
async def test_releases_list_maps_rows_and_aggregates(monkeypatch):
    release_date = datetime(2099, 1, 1)
    row = (5, "Upcoming", release_date, "steam", "RU desc", "EN desc", "cover", 3, True)
    session = FakeSession(
        [
            FakeResult(scalar=7),
            FakeResult(scalar=1),
            FakeResult(rows=[row]),
            FakeResult(scalar=2),
            FakeResult(scalar=4),
        ]
    )
    monkeypatch.setattr(releases, "game_tags", AsyncMock(return_value=("PC", "RPG")))
    recommenders = [{"user_login": "tabula", "display_name": "Tabula"}]
    monkeypatch.setattr(releases, "game_recommenders", AsyncMock(return_value=recommenders))

    items, total, total_all, aggregates = await releases.list_releases(
        session,
        streamer_id=3,
        limit=10,
        offset=0,
        query=ListQuery(
            search="upcoming",
            sort="recommenders",
            direction="desc",
            filters=["steam", "interested", "tag:rpg", "rec:tabula"],
        ),
    )

    assert (total, total_all, aggregates) == (1, 7, {"interested": 2, "released": 4})
    assert items[0]["name"] == "Upcoming"
    assert items[0]["interested"] is True
    assert items[0]["tags"] == "PC | RPG"
    assert items[0]["recommenders_list"] == recommenders
    sql = _sql(session.statements[2])
    assert "ILIKE" in sql.upper()
    assert "steam_url" in sql and "interested" in sql
    assert "rpg" in sql and "tabula" in sql
    assert "LIMIT" in _sql(session.statements[2]).upper()


@pytest.mark.asyncio
async def test_recommendations_list_maps_released_and_streamed_statuses(monkeypatch):
    release_date = datetime(2020, 1, 1)
    rows = [
        (1, "Released Game", release_date, "steam", 80, "cover1", "ru", "en", 3),
        (2, "Streamed Game", release_date, None, None, "cover2", None, None, 1),
    ]
    session = FakeSession(
        [
            FakeResult(scalar=8),
            FakeResult(scalar=2),
            FakeResult(rows=rows),
            FakeResult(rows=[(2,)]),
            FakeResult(scalar=1),
            FakeResult(scalar=4),
        ]
    )
    monkeypatch.setattr(
        recommendations,
        "game_recommenders",
        AsyncMock(
            side_effect=[
                [{"user_login": "tabula", "display_name": "Tabula"}],
                [{"user_login": "twitch", "display_name": "Twitch"}],
            ]
        ),
    )
    monkeypatch.setattr(recommendations, "game_tags", AsyncMock(return_value=("PC", "Action")))

    items, total, total_all, aggregates = await recommendations.list_recommendations(
        session,
        limit=10,
        offset=0,
        query=ListQuery(search="game", sort="votes", direction="desc", filters=["steam"]),
    )

    assert (total, total_all, aggregates) == (2, 8, {"with_score": 1, "votes": 4})
    assert items[0]["status"] == "released"
    assert items[0]["recommenders_list"][0]["user_login"] == "tabula"
    assert items[1]["status"] == "streamed"
    assert items[1]["recommenders_list"] == []
    sql = _sql(session.statements[2])
    assert "ILIKE" in sql.upper()
    assert "steam_url" in sql
    assert "LIMIT" in sql.upper()


@pytest.mark.asyncio
async def test_bot_command_list_filters_anonymous_rows_and_maps_popularity():
    row = SimpleNamespace(
        id=4,
        name="games",
        description="Game stats",
        bot_name="self",
        is_visible=True,
        is_active=True,
        access_level=None,
        usage_count=12,
        rank=1,
    )
    session = FakeSession(
        [
            FakeResult(scalar=9),
            FakeResult(scalar=2),
            FakeResult(scalar=1),
            FakeResult(rows=[row]),
        ]
    )

    items, total, total_all, aggregates = await bot_commands.list_bot_commands(
        session,
        limit=10,
        offset=3,
        query=ListQuery(search="games", sort="usage", direction="desc"),
        actor=None,
    )

    assert (total, total_all, aggregates) == (2, 9, {"total": 9, "bots": 1})
    assert items[0]["usage_count"] == 12
    assert items[0]["rank"] == 1
    assert items[0]["access_level"] == "user"
    first_sql = _sql(session.statements[0])
    assert "is_visible IS true" in first_sql
    assert "is_active IS true" in first_sql
    assert "access_level IN ('user')" in first_sql
    assert "LIMIT 10 OFFSET 3" in _sql(session.statements[3])


@pytest.mark.asyncio
async def test_bot_command_detail_hides_inaccessible_command_before_usage_queries():
    hidden = SimpleNamespace(access_level="admin", is_visible=False, is_active=True)
    session = FakeSession([FakeResult(scalar_values=[hidden])])

    result = await bot_commands.get_bot_command_detail(
        session, command_name=" !hidden ", actor=None
    )

    assert result is None
    assert len(session.statements) == 1
    assert await bot_commands.get_bot_command_detail(
        session, command_name=" ! ", actor=None
    ) is None


@pytest.mark.asyncio
async def test_bot_command_detail_maps_aliases_and_usage_history():
    command = SimpleNamespace(
        id=4,
        name="custom",
        description="Description",
        details=None,
        examples=None,
        bot_name="self",
        access_level=None,
        is_visible=False,
        is_active=False,
    )
    month = datetime(2026, 11, 1)
    session = FakeSession(
        [
            FakeResult(scalar_values=[command]),
            FakeResult(scalar_values=["alias"]),
            FakeResult(scalar=(15, 5, datetime(2026, 11, 30), 4)),
            FakeResult(rows=[(month, 6)]),
        ]
    )

    result = await bot_commands.get_bot_command_detail(
        session,
        command_name="!CUSTOM",
        actor=Actor(user_id=1, role=Role.ADMIN),
    )

    assert result["name"] == "custom"
    assert result["details"] == "Description"
    assert result["examples"] == []
    assert result["aliases"] == ["alias"]
    assert result["access_level"] == "user"
    assert result["usage_count"] == 15
    assert result["usage_last_30_days"] == 4
    assert result["unique_users"] == 5
    assert result["usage_by_month"] == [{"month": "2026-11", "count": 6}]
