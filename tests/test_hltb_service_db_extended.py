"""HLTB: get_hltb_info, enrichment, URL-lookup и auto-upgrade без сети."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import hltb_service


class FakeResult:
    def __init__(self, *, scalar=None, scalars_rows=None):
        self._scalar = scalar
        self._scalars_rows = scalars_rows or []

    def scalar_one_or_none(self):
        return self._scalar

    def scalars(self):
        return self

    def all(self):
        return self._scalars_rows

    def first(self):
        return self._scalars_rows[0] if self._scalars_rows else None


class FakeSession:
    def __init__(self, results=(), get_map=None):
        self.results = iter(results)
        self.get_map = get_map or {}
        self.commits = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def execute(self, _stmt):
        return next(self.results)

    async def get(self, model, key):
        return self.get_map.get((model, key))

    async def commit(self):
        self.commits += 1


def _entry(**overrides):
    values = dict(
        game_id=84121,
        game_name="Unravel Two",
        similarity=0.95,
        main_story=8.0,
        main_extra=12.0,
        completionist=18.0,
        all_styles=10.0,
        coop_time=7.0,
        mp_time=None,
        review_score=85,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def _meta(**overrides):
    values = dict(
        hltb_name="Unravel Two",
        hltb_all_styles=10,
        hltb_main_story=8,
        hltb_main_extra=12,
        hltb_completionist=18,
        hltb_coop=7,
        hltb_multiplayer=None,
        hltb_review_score=85,
        synced_at=hltb_service.utc_now_naive(),
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def test_upgrade_helpers_success_and_failure(monkeypatch):
    monkeypatch.setattr(
        hltb_service.subprocess,
        "run",
        lambda *_a, **_k: SimpleNamespace(returncode=0),
    )
    assert hltb_service._run_pip_upgrade_hltb()

    monkeypatch.setattr(
        hltb_service.subprocess,
        "run",
        lambda *_a, **_k: SimpleNamespace(returncode=1),
    )
    assert not hltb_service._run_pip_upgrade_hltb()

    def boom(*_a, **_k):
        raise RuntimeError("pip")

    monkeypatch.setattr(hltb_service.subprocess, "run", boom)
    assert not hltb_service._run_pip_upgrade_hltb()


def test_reload_hltb_modules_success_and_failure(monkeypatch):
    reload = AsyncMock()
    monkeypatch.setattr(hltb_service.importlib, "reload", lambda module: module)
    assert hltb_service._reload_hltb_modules()
    assert hltb_service.HowLongToBeat is not None

    def boom(_module):
        raise RuntimeError("reload")

    monkeypatch.setattr(hltb_service.importlib, "reload", boom)
    assert not hltb_service._reload_hltb_modules()


@pytest.mark.asyncio
async def test_maybe_upgrade_hltb_lib_cooldown_and_failures(monkeypatch):
    monkeypatch.setattr(hltb_service, "HLTB_AUTO_UPGRADE", True)
    monkeypatch.setattr(hltb_service, "HLTB_UPGRADE_COOLDOWN_SECONDS", 3600)
    monkeypatch.setattr(hltb_service.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(hltb_service, "_HLTB_LAST_UPGRADE_AT", 99.0)
    assert not await hltb_service._maybe_upgrade_hltb_lib()

    monkeypatch.setattr(hltb_service, "_HLTB_LAST_UPGRADE_AT", -10000.0)
    monkeypatch.setattr(hltb_service, "_run_pip_upgrade_hltb", lambda: False)
    assert not await hltb_service._maybe_upgrade_hltb_lib()

    monkeypatch.setattr(hltb_service, "_HLTB_LAST_UPGRADE_AT", -10000.0)
    monkeypatch.setattr(hltb_service, "_run_pip_upgrade_hltb", lambda: True)
    monkeypatch.setattr(hltb_service, "_reload_hltb_modules", lambda: False)
    assert not await hltb_service._maybe_upgrade_hltb_lib()

    monkeypatch.setattr(hltb_service, "_HLTB_LAST_UPGRADE_AT", -10000.0)
    monkeypatch.setattr(hltb_service, "_reload_hltb_modules", lambda: True)
    assert await hltb_service._maybe_upgrade_hltb_lib()


@pytest.mark.asyncio
async def test_find_game_returns_none_without_canonical_or_matches(monkeypatch):
    db = FakeSession([FakeResult(scalars_rows=[])])
    monkeypatch.setattr(hltb_service, "AsyncSessionLocal", lambda: db)
    assert await hltb_service._find_game("!!!") is None

    db = FakeSession(
        [FakeResult(scalars_rows=[]), FakeResult(scalars_rows=[SimpleNamespace(id=1, name="Other")])]
    )
    monkeypatch.setattr(hltb_service, "AsyncSessionLocal", lambda: db)
    assert await hltb_service._find_game("Unravel 9") is None


@pytest.mark.asyncio
async def test_apply_igdb_enrichment_skips_or_writes(monkeypatch):
    monkeypatch.setattr(hltb_service, "fetch_igdb_metadata", AsyncMock(return_value=None))
    session = FakeSession()
    await hltb_service._apply_igdb_enrichment(session, 1, await hltb_service._fetch_enrichment("Game"))

    meta = SimpleNamespace(
        source_game_id=77,
        title="IGDB Game",
        release_date=None,
        steam_url="steam",
        igdb_score=90,
        description_short="desc",
        cover_url="cover",
        source_payload=json.dumps({"total_rating": 88.5}),
    )
    monkeypatch.setattr(hltb_service, "fetch_igdb_metadata", AsyncMock(return_value=meta))
    session = FakeSession([FakeResult(scalar=None)])
    patch = AsyncMock()
    monkeypatch.setattr(hltb_service, "apply_igdb_patch", patch)

    await hltb_service._apply_igdb_enrichment(session, 1, await hltb_service._fetch_enrichment("Game"))

    kwargs = patch.await_args.kwargs
    assert kwargs["patch"]["igdb_id"] == "77"
    assert kwargs["patch"]["igdb_score"] == 88.5

    # Чужой holder уже владеет igdb_id — не перезаписываем.
    session = FakeSession([FakeResult(scalar=2)])
    patch = AsyncMock()
    monkeypatch.setattr(hltb_service, "apply_igdb_patch", patch)
    await hltb_service._apply_igdb_enrichment(session, 1, await hltb_service._fetch_enrichment("Game"))
    assert "igdb_id" not in patch.await_args.kwargs["patch"]

    # Битый JSON — остальные поля пишутся, score нет.
    meta.source_payload = "{bad"
    session = FakeSession([FakeResult(scalar=None)])
    patch = AsyncMock()
    monkeypatch.setattr(hltb_service, "apply_igdb_patch", patch)
    await hltb_service._apply_igdb_enrichment(session, 1, await hltb_service._fetch_enrichment("Game"))
    assert "igdb_score" not in patch.await_args.kwargs["patch"]


@pytest.mark.asyncio
async def test_store_and_return_search_and_empty_meta_errors(monkeypatch):
    monkeypatch.setattr(
        hltb_service,
        "_search_hltb_with_retries",
        AsyncMock(return_value=(None, True)),
    )
    message, error = await hltb_service._store_and_return("Game")
    assert message is None
    assert "Game" in error

    monkeypatch.setattr(
        hltb_service,
        "_search_hltb_with_retries",
        AsyncMock(return_value=(None, False)),
    )
    message, error = await hltb_service._store_and_return("Game")
    assert message is None
    assert "HowLongToBeat" in error

    entry = _entry()
    monkeypatch.setattr(
        hltb_service,
        "_search_hltb_with_retries",
        AsyncMock(return_value=(entry, True)),
    )
    monkeypatch.setattr(
        hltb_service, "_resolve_game", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(
        hltb_service, "_build_message", lambda *_a, **_k: None
    )
    monkeypatch.setattr(hltb_service, "AsyncSessionLocal", lambda: FakeSession())
    message, error = await hltb_service._store_and_return("Game")
    assert message is None
    assert "Game" in error


@pytest.mark.asyncio
async def test_store_and_return_meta_missing_and_message_none(monkeypatch):
    entry = _entry()
    monkeypatch.setattr(
        hltb_service,
        "_search_hltb_with_retries",
        AsyncMock(return_value=(entry, True)),
    )
    game = SimpleNamespace(id=7, name="Unravel Two")
    monkeypatch.setattr(hltb_service, "_resolve_game", AsyncMock(return_value=game))
    monkeypatch.setattr(hltb_service, "fetch_igdb_metadata", AsyncMock(return_value=None))
    monkeypatch.setattr(hltb_service, "_apply_igdb_enrichment", AsyncMock())
    monkeypatch.setattr(hltb_service, "apply_hltb_patch", AsyncMock())
    db = FakeSession(get_map={})
    monkeypatch.setattr(hltb_service, "AsyncSessionLocal", lambda: db)
    message, error = await hltb_service._store_and_return("Unravel Two")
    assert message is None
    assert "Unravel Two" in error

    db = FakeSession(get_map={(hltb_service.GameMetadataHLTB, 7): _meta()})
    monkeypatch.setattr(hltb_service, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(hltb_service, "_build_message", lambda *_a, **_k: None)
    message, error = await hltb_service._store_and_return("Unravel Two")
    assert message is None
    assert "Unravel Two" in error


@pytest.mark.asyncio
async def test_get_hltb_info_current_category_metadata_and_error(monkeypatch):
    monkeypatch.setattr(hltb_service, "get_current_game", AsyncMock(return_value=None))
    assert "определить" in await hltb_service.get_hltb_info(None)

    monkeypatch.setattr(
        hltb_service, "get_current_game", AsyncMock(return_value="Just Chatting")
    )
    assert await hltb_service.get_hltb_info(None) == hltb_service.HLTB_COMMAND_DESCRIPTION

    row = SimpleNamespace(
        name="Unravel Two",
        hltb_metadata=_meta(),
        hltb_last_refresh_attempt_at=None,
    )
    monkeypatch.setattr(hltb_service, "_find_game", AsyncMock(return_value=row))
    result = await hltb_service.get_hltb_info("Unravel Two")
    assert "Unravel Two" in result
    assert "HowLongToBeat" in result

    row = SimpleNamespace(name="Unravel Two", hltb_metadata=_meta())
    monkeypatch.setattr(hltb_service, "_find_game", AsyncMock(return_value=row))
    monkeypatch.setattr(hltb_service, "_build_message", lambda *_a, **_k: None)
    monkeypatch.setattr(
        hltb_service,
        "_store_and_return",
        AsyncMock(return_value=(None, None)),
    )
    assert await hltb_service.get_hltb_info("Unravel Two") == "Нет данных по игре"

    monkeypatch.setattr(
        hltb_service,
        "_store_and_return",
        AsyncMock(return_value=(None, "boom")),
    )
    assert await hltb_service.get_hltb_info("Unravel Two") == "boom"


@pytest.mark.asyncio
async def test_find_game_by_hltb_id(monkeypatch):
    db = FakeSession([FakeResult(scalar=None)])
    assert await hltb_service._find_game_by_hltb_id(db, "1") is None

    game = SimpleNamespace(id=3)
    db = FakeSession([FakeResult(scalar=3)], get_map={(hltb_service.Game, 3): game})
    assert await hltb_service._find_game_by_hltb_id(db, "1") is game


@pytest.mark.asyncio
async def test_lookup_hltb_by_url_resolution_paths(monkeypatch):
    assert await hltb_service.lookup_hltb_by_url("https://example.com") is None

    monkeypatch.setattr(hltb_service, "_fetch_hltb_entry_by_id", AsyncMock(return_value=None))
    assert await hltb_service.lookup_hltb_by_url("https://howlongtobeat.com/game/1") is None

    entry = _entry()
    monkeypatch.setattr(
        hltb_service, "_fetch_hltb_entry_by_id", AsyncMock(return_value=entry)
    )
    game = SimpleNamespace(id=3, name="Existing")
    db = FakeSession(get_map={(hltb_service.Game, 3): game})
    monkeypatch.setattr(hltb_service, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(
        hltb_service, "_find_game_by_hltb_id", AsyncMock(return_value=game)
    )
    result = await hltb_service.lookup_hltb_by_url("https://howlongtobeat.com/game/1")
    assert result["game_id"] == 3
    assert result["already_added"] is True
    assert result["hltb_name"] == "Unravel Two"

    db = FakeSession()
    monkeypatch.setattr(hltb_service, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(
        hltb_service, "_find_game_by_hltb_id", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(hltb_service, "_find_game", AsyncMock(return_value=None))
    result = await hltb_service.lookup_hltb_by_url("https://howlongtobeat.com/game/1")
    assert result["game_id"] is None
    assert result["game_name"] == "Unravel Two"
    assert result["already_added"] is False


@pytest.mark.asyncio
async def test_add_hltb_game_by_url_paths(monkeypatch):
    assert await hltb_service.add_hltb_game_by_url("bad") is None

    monkeypatch.setattr(hltb_service, "_fetch_hltb_entry_by_id", AsyncMock(return_value=None))
    assert await hltb_service.add_hltb_game_by_url("https://howlongtobeat.com/game/1") is None

    entry = _entry()
    monkeypatch.setattr(
        hltb_service, "_fetch_hltb_entry_by_id", AsyncMock(return_value=entry)
    )
    game = SimpleNamespace(id=5, name="Existing")
    db = FakeSession(get_map={(hltb_service.Game, 5): game})
    db.get_map[(hltb_service.GameMetadataHLTB, 5)] = _meta()
    monkeypatch.setattr(hltb_service, "AsyncSessionLocal", lambda: db)
    patch = AsyncMock()
    monkeypatch.setattr(hltb_service, "apply_hltb_patch", patch)
    monkeypatch.setattr(hltb_service, "fetch_igdb_metadata", AsyncMock(return_value=None))
    monkeypatch.setattr(hltb_service, "_apply_igdb_enrichment", AsyncMock())
    result = await hltb_service.add_hltb_game_by_url(
        "https://howlongtobeat.com/game/1", game_id=5
    )
    assert result["game_id"] == 5
    assert result["game_name"] == "Existing"
    assert db.commits == 1
    patch.assert_awaited_once()

    # Без game_id и без совпадений — создаём игру.
    db = FakeSession()
    created = SimpleNamespace(id=9, name="Unravel Two")
    monkeypatch.setattr(hltb_service, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(
        hltb_service, "_find_game_by_hltb_id", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(hltb_service, "_find_game", AsyncMock(return_value=None))
    monkeypatch.setattr(
        "pipeline.load.load_recommendations.create_game",
        AsyncMock(return_value=created),
    )
    db.get_map[(hltb_service.GameMetadataHLTB, 9)] = _meta()
    result = await hltb_service.add_hltb_game_by_url(
        "https://howlongtobeat.com/game/1"
    )
    assert result["game_id"] == 9

    # Нет имени и нет игры — None.
    entry.game_name = ""
    monkeypatch.setattr(
        hltb_service, "_fetch_hltb_entry_by_id", AsyncMock(return_value=entry)
    )
    db = FakeSession()
    monkeypatch.setattr(hltb_service, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(
        hltb_service, "_find_game_by_hltb_id", AsyncMock(return_value=None)
    )
    assert await hltb_service.add_hltb_game_by_url(
        "https://howlongtobeat.com/game/1"
    ) is None
