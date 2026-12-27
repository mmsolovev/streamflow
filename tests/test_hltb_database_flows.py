from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from database.models import Game, GameMetadataHLTB
from pipeline.load import load_recommendations
from services import hltb_service


class FakeResult:
    def __init__(self, *, rows=(), scalar=None):
        self.rows = list(rows)
        self.scalar = scalar

    def scalars(self):
        return self

    def first(self):
        return self.rows[0] if self.rows else None

    def all(self):
        return self.rows

    def scalar_one_or_none(self):
        return self.scalar


class FakeSession:
    def __init__(self, results=(), get_map=None):
        self.results = iter(results)
        self.get_map = get_map or {}
        self.statements = []
        self.commits = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def execute(self, statement):
        self.statements.append(statement)
        return next(self.results)

    async def get(self, model, key):
        return self.get_map.get((model, key))

    async def commit(self):
        self.commits += 1


def _entry():
    return SimpleNamespace(
        game_id=88,
        game_name="Unravel Two",
        similarity=0.99,
        main_story=8.0,
        main_extra=12.0,
        completionist=18.0,
        all_styles=10.0,
        coop_time=7.0,
        mp_time=None,
        review_score=85,
    )


def _metadata(name="Unravel Two"):
    return SimpleNamespace(
        hltb_name=name,
        hltb_all_styles=10,
        hltb_main_story=8,
        hltb_main_extra=12,
        hltb_completionist=18,
        hltb_coop=7,
        hltb_multiplayer=None,
    )


@pytest.mark.asyncio
async def test_find_game_uses_exact_query_then_canonical_name_fallback(monkeypatch):
    exact_session = FakeSession([FakeResult(rows=[SimpleNamespace(id=1, name="Unravel Two")])])
    monkeypatch.setattr(hltb_service, "AsyncSessionLocal", lambda: exact_session)

    exact = await hltb_service._find_game("Unravel Two")
    assert exact.name == "Unravel Two"
    assert len(exact_session.statements) == 1

    candidates = [
        SimpleNamespace(id=8, name="Unravel II", hltb_metadata=None),
        SimpleNamespace(id=3, name="Unravel Two", hltb_metadata=SimpleNamespace()),
    ]
    fallback_session = FakeSession([
        FakeResult(rows=[]), FakeResult(rows=candidates), FakeResult(rows=[candidates[1]])
    ])
    monkeypatch.setattr(hltb_service, "AsyncSessionLocal", lambda: fallback_session)

    result = await hltb_service._find_game("UNRAVEL 2")

    assert result is candidates[1]
    assert len(fallback_session.statements) == 3
    assert list(fallback_session.statements[1].selected_columns.keys()) == ["id", "name"]


@pytest.mark.asyncio
async def test_resolve_game_reuses_existing_or_hltb_holder_without_creating_rows():
    existing = SimpleNamespace(id=3, name="Canonical")
    session = FakeSession(get_map={(Game, 3): existing})

    assert await hltb_service._resolve_game(
        session, "query", _entry(), SimpleNamespace(id=3), allow_create=True
    ) is existing
    assert not session.statements

    held = SimpleNamespace(id=9, name="Holder")
    holder_session = FakeSession(
        [FakeResult(scalar=9)],
        get_map={(Game, 9): held},
    )
    assert await hltb_service._resolve_game(
        holder_session, "another title", _entry(), None, allow_create=False
    ) is held
    assert "game_metadata_hltb.hltb_id" in str(holder_session.statements[0])


@pytest.mark.asyncio
async def test_resolve_game_does_not_create_chat_typo_and_creates_authoritative_name(
    monkeypatch,
):
    no_holder = FakeSession([FakeResult(scalar=None)])

    assert await hltb_service._resolve_game(
        no_holder, "chat typo", _entry(), None, allow_create=False
    ) is None

    game = SimpleNamespace(id=23, name="Authoritative")
    create = AsyncMock(return_value=game)
    monkeypatch.setattr(load_recommendations, "create_game", create)
    create_session = FakeSession([FakeResult(scalar=None)])

    result = await hltb_service._resolve_game(
        create_session, "Authoritative", _entry(), None, allow_create=True
    )

    assert result is game
    create.assert_awaited_once_with(create_session, name="Authoritative")


@pytest.mark.asyncio
async def test_store_and_return_uses_existing_game_session_without_network_or_real_db(
    monkeypatch,
):
    game = SimpleNamespace(id=7, name="Unravel Two")
    meta = _metadata()
    session = FakeSession(
        get_map={(Game, 7): game, (GameMetadataHLTB, 7): meta}
    )
    monkeypatch.setattr(hltb_service, "_search_hltb_with_retries", AsyncMock(return_value=(_entry(), True)))
    monkeypatch.setattr(hltb_service, "AsyncSessionLocal", lambda: session)
    patch_hltb = AsyncMock()
    monkeypatch.setattr(hltb_service, "apply_hltb_patch", patch_hltb)
    enrich_igdb = AsyncMock()
    monkeypatch.setattr(hltb_service, "fetch_igdb_metadata", AsyncMock(return_value=None))
    monkeypatch.setattr(hltb_service, "_apply_igdb_enrichment", enrich_igdb)

    message, error = await hltb_service._store_and_return(
        "Unravel Two",
        existing_game=SimpleNamespace(id=7),
        allow_create=False,
    )

    assert error is None
    assert message.startswith("Прохождение Unravel Two")
    patch_hltb.assert_awaited_once()
    enrich_igdb.assert_awaited_once_with(session, 7, None)
    assert session.commits == 1
