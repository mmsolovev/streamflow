from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from services import hltb_service as hltb


def _entry(**overrides):
    values = {
        "game_id": 321,
        "game_name": "Example Game",
        "similarity": 0.95,
        "main_story": 12.0,
        "main_extra": 18.0,
        "completionist": 30.0,
        "all_styles": 15.0,
        "coop_time": None,
        "mp_time": None,
        "review_score": 88,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class _Session:
    def __init__(self, meta=None):
        self.meta = meta
        self.committed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def commit(self):
        self.committed = True

    async def get(self, model, _key):
        if model is hltb.GameMetadataHLTB:
            return self.meta
        return None


def test_search_hltb_deduplicates_results_across_fallback_queries(monkeypatch):
    query_calls = []
    weak = _entry(game_id=1, similarity=0.61)
    strongest = _entry(game_id=2, similarity=0.99)
    client = SimpleNamespace(
        search=Mock(
            side_effect=lambda query, **_: (
                query_calls.append(query) or [weak, strongest, _entry(game_id=1, similarity=0.8)]
            )
        )
    )
    monkeypatch.setattr(hltb, "HowLongToBeat", Mock(return_value=client))

    result = hltb._search_hltb("Example! -- subtitle")

    assert result is strongest
    assert query_calls == ["Example! -- subtitle", "Example -- subtitle", "Example!"]


def test_search_hltb_raises_for_failed_search_response(monkeypatch):
    client = SimpleNamespace(search=Mock(return_value=None))
    monkeypatch.setattr(hltb, "HowLongToBeat", Mock(return_value=client))

    with pytest.raises(ConnectionError):
        hltb._search_hltb("Example")


@pytest.mark.asyncio
async def test_search_with_retries_returns_success_without_upgrade(monkeypatch):
    entry = _entry()
    monkeypatch.setattr(hltb, "_search_hltb", Mock(return_value=entry))

    result, service_ok = await hltb._search_hltb_with_retries("Example")

    assert (result, service_ok) == (entry, True)


@pytest.mark.asyncio
async def test_search_with_retries_retries_connection_error(monkeypatch):
    entry = _entry()
    search = Mock(side_effect=[ConnectionError("offline"), entry])
    upgrade = AsyncMock(return_value=False)
    sleep = AsyncMock()
    monkeypatch.setattr(hltb, "_search_hltb", search)
    monkeypatch.setattr(hltb, "_maybe_upgrade_hltb_lib", upgrade)
    monkeypatch.setattr(hltb.asyncio, "sleep", sleep)

    result, service_ok = await hltb._search_hltb_with_retries("Example")

    assert result is entry
    assert service_ok is True
    assert search.call_count == 2
    upgrade.assert_awaited_once()
    sleep.assert_awaited_once_with(2.0)


@pytest.mark.asyncio
async def test_search_with_retries_stops_on_unexpected_error(monkeypatch):
    search = Mock(side_effect=ValueError("bad payload"))
    monkeypatch.setattr(hltb, "_search_hltb", search)

    result, service_ok = await hltb._search_hltb_with_retries("Example")

    assert result is None
    assert service_ok is False
    search.assert_called_once()


@pytest.mark.asyncio
async def test_search_with_retries_reports_empty_success(monkeypatch):
    monkeypatch.setattr(hltb, "_search_hltb", Mock(return_value=None))

    result, service_ok = await hltb._search_hltb_with_retries("Example")

    assert result is None
    assert service_ok is True


@pytest.mark.asyncio
async def test_store_and_return_distinguishes_not_found_from_service_error(monkeypatch):
    monkeypatch.setattr(
        hltb, "_search_hltb_with_retries", AsyncMock(return_value=(None, True))
    )
    message, error = await hltb._store_and_return("Unknown Game")
    assert message is None
    assert "Не удалось найти информацию" in error

    monkeypatch.setattr(
        hltb, "_search_hltb_with_retries", AsyncMock(return_value=(None, False))
    )
    message, error = await hltb._store_and_return("Unknown Game")
    assert message is None
    assert "недоступен" in error


@pytest.mark.asyncio
async def test_store_and_return_formats_result_without_persisting_unknown_chat_game(
    monkeypatch,
):
    entry = _entry()
    session = _Session()
    monkeypatch.setattr(hltb, "_search_hltb_with_retries", AsyncMock(return_value=(entry, True)))
    resolve = AsyncMock(return_value=None)
    monkeypatch.setattr(hltb, "_resolve_game", resolve)
    monkeypatch.setattr(hltb, "AsyncSessionLocal", Mock(return_value=session))

    message, error = await hltb._store_and_return("Typed Game", allow_create=False)

    assert error is None
    assert message.startswith("Прохождение Example Game по HowLongToBeat:")
    resolve.assert_awaited_once()
    assert session.committed is False


@pytest.mark.asyncio
async def test_store_and_return_persists_enrichment_for_existing_game(monkeypatch):
    entry = _entry()
    game = SimpleNamespace(id=7)
    meta = SimpleNamespace(
        hltb_name="Example Game",
        hltb_all_styles=15,
        hltb_main_story=12,
        hltb_main_extra=18,
        hltb_completionist=30,
        hltb_coop=None,
        hltb_multiplayer=None,
    )
    session = _Session(meta)
    monkeypatch.setattr(hltb, "_search_hltb_with_retries", AsyncMock(return_value=(entry, True)))
    monkeypatch.setattr(hltb, "_resolve_game", AsyncMock(return_value=game))
    apply_patch = AsyncMock()
    monkeypatch.setattr(hltb, "apply_hltb_patch", apply_patch)
    enrich = AsyncMock()
    monkeypatch.setattr(hltb, "fetch_igdb_metadata", AsyncMock(return_value=None))
    monkeypatch.setattr(hltb, "_apply_igdb_enrichment", enrich)
    monkeypatch.setattr(hltb, "AsyncSessionLocal", Mock(return_value=session))

    message, error = await hltb._store_and_return("Example Game", existing_game=game)

    assert error is None
    assert message.startswith("Прохождение Example Game")
    apply_patch.assert_awaited_once()
    enrich.assert_awaited_once_with(session, 7, None)
    assert session.committed is True


@pytest.mark.asyncio
async def test_store_and_return_handles_missing_metadata_after_commit(monkeypatch):
    entry = _entry()
    game = SimpleNamespace(id=3)
    session = _Session(meta=None)
    monkeypatch.setattr(hltb, "_search_hltb_with_retries", AsyncMock(return_value=(entry, True)))
    monkeypatch.setattr(hltb, "_resolve_game", AsyncMock(return_value=game))
    monkeypatch.setattr(hltb, "apply_hltb_patch", AsyncMock())
    monkeypatch.setattr(hltb, "fetch_igdb_metadata", AsyncMock(return_value=None))
    monkeypatch.setattr(hltb, "_apply_igdb_enrichment", AsyncMock())
    monkeypatch.setattr(hltb, "AsyncSessionLocal", Mock(return_value=session))

    message, error = await hltb._store_and_return("Example Game", existing_game=game)

    assert message is None
    assert "Не удалось найти информацию" in error


@pytest.mark.asyncio
async def test_get_hltb_info_handles_missing_current_game(monkeypatch):
    monkeypatch.setattr(hltb, "get_current_game", AsyncMock(return_value=None))

    assert "текущую категорию" in await hltb.get_hltb_info(None)


@pytest.mark.asyncio
async def test_get_hltb_info_ignores_non_game_stream_category(monkeypatch):
    monkeypatch.setattr(hltb, "get_current_game", AsyncMock(return_value="Just Chatting"))
    find = AsyncMock()
    monkeypatch.setattr(hltb, "_find_game", find)

    assert await hltb.get_hltb_info(None) == hltb.HLTB_COMMAND_DESCRIPTION
    find.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_hltb_info_uses_cached_metadata(monkeypatch):
    meta = SimpleNamespace(
        hltb_name="Cached Name",
        hltb_all_styles=15,
        hltb_main_story=None,
        hltb_main_extra=None,
        hltb_completionist=None,
        hltb_coop=None,
        hltb_multiplayer=None,
        synced_at=None,
    )
    row = SimpleNamespace(id=15, name="Cached Name", hltb_metadata=meta, hltb_last_refresh_attempt_at=None)
    monkeypatch.setattr(hltb, "_find_game", AsyncMock(return_value=row))
    schedule = Mock()
    monkeypatch.setattr(hltb, "schedule_hltb_refresh", schedule)
    store = AsyncMock()
    monkeypatch.setattr(hltb, "_store_and_return", store)

    message = await hltb.get_hltb_info(" Cached Name ")

    assert message.startswith("Прохождение Cached Name")
    schedule.assert_called_once_with(15)
    store.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_hltb_info_falls_back_to_store_result_or_error(monkeypatch):
    row = SimpleNamespace(name="Typed", hltb_metadata=None)
    monkeypatch.setattr(hltb, "_find_game", AsyncMock(return_value=row))
    monkeypatch.setattr(
        hltb, "_store_and_return", AsyncMock(return_value=(None, "service unavailable"))
    )

    assert await hltb.get_hltb_info('"Typed"') == "service unavailable"

    monkeypatch.setattr(
        hltb, "_store_and_return", AsyncMock(return_value=(None, None))
    )
    assert await hltb.get_hltb_info("Typed") == "Нет данных по игре"


@pytest.mark.asyncio
async def test_get_hltb_summary_returns_only_first_message_block(monkeypatch):
    monkeypatch.setattr(
        hltb, "get_hltb_info", AsyncMock(return_value="Прохождение Hades: 10 ч | Сюжет: 8 ч")
    )

    assert await hltb.get_hltb_summary("Hades") == "Прохождение Hades: 10 ч"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    ["MrDestructoid сервис недоступен", "Не удалось найти информацию"],
)
async def test_get_hltb_summary_rejects_non_summary_response(monkeypatch, response):
    monkeypatch.setattr(hltb, "get_hltb_info", AsyncMock(return_value=response))

    assert await hltb.get_hltb_summary("Hades") is None


@pytest.mark.asyncio
async def test_get_hltb_summary_skips_non_game_categories(monkeypatch):
    info = AsyncMock()
    monkeypatch.setattr(hltb, "get_hltb_info", info)

    assert await hltb.get_hltb_summary("Music") is None
    info.assert_not_awaited()


@pytest.mark.asyncio
async def test_fetch_hltb_entry_by_id_retries_then_returns_entry(monkeypatch):
    entry = _entry()
    client = SimpleNamespace(search_from_id=Mock(side_effect=[RuntimeError(), entry]))
    monkeypatch.setattr(hltb, "HowLongToBeat", Mock(return_value=client))
    sleep = AsyncMock()
    monkeypatch.setattr(hltb.asyncio, "sleep", sleep)

    assert await hltb._fetch_hltb_entry_by_id(321) is entry
    assert client.search_from_id.call_count == 2
    sleep.assert_awaited_once_with(2.0)


@pytest.mark.asyncio
async def test_fetch_hltb_entry_by_id_returns_none_after_retries(monkeypatch):
    client = SimpleNamespace(search_from_id=Mock(return_value=None))
    monkeypatch.setattr(hltb, "HowLongToBeat", Mock(return_value=client))
    monkeypatch.setattr(hltb.asyncio, "sleep", AsyncMock())

    assert await hltb._fetch_hltb_entry_by_id(321) is None
    assert client.search_from_id.call_count == 3
