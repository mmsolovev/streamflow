from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.dialects import postgresql

from backend.repositories._shared import effective_release_date
from pipeline.orchestrator import data_sync, refresh_steam_metadata as refresh
from services import steam_service as steam


@pytest.mark.parametrize("label, expected", [
    ("14 Jan, 2027", date(2027, 1, 14)),
    ("14 Jan 2027", date(2027, 1, 14)),
    ("Jan 14, 2027", date(2027, 1, 14)),
    ("January 2027", None),
    ("31 Feb, 2027", None),
])
def test_store_date_without_time(label, expected):
    assert refresh.release_date_values(None, label) == {
        "steam_release_date": expected, "steam_release_at": None,
    }


async def test_store_release_times_distinguish_timestamps_from_placeholders(monkeypatch):
    exact = datetime(2027, 1, 14, 22, 15, tzinfo=UTC)
    read = AsyncMock(return_value={"response": {"store_items": [
        {"appid": 1, "success": 1, "release": {
            "steam_release_date": int(exact.timestamp()), "coming_soon_display": "date_full",
        }},
        {"appid": 2, "success": 1, "release": {
            "steam_release_date": int(exact.timestamp()), "coming_soon_display": "date_year",
        }},
        {"appid": 3, "success": 1, "release": {"steam_release_date": 0}},
        {"appid": 4, "success": 2},
    ]}})
    monkeypatch.setattr(steam, "_read", read)

    assert await steam.get_release_times(object(), (1, 2, 3, 4)) == {1: exact, 2: None, 3: None}
    assert refresh.release_date_values(exact, "14 Jan, 2027") == {
        "steam_release_date": date(2027, 1, 15), "steam_release_at": exact,
    }


async def test_daily_steam_refresh_stores_date_only_and_leaves_missing_items_alone(monkeypatch):
    exact = datetime(2027, 1, 14, 8, tzinfo=UTC)
    urls = {appid: f"https://store.steampowered.com/app/{appid}/" for appid in (10, 20, 30)}
    factory = MagicMock()
    factory.return_value.__aenter__.return_value = SimpleNamespace(execute=AsyncMock(
        return_value=SimpleNamespace(all=lambda: list(urls.items())),
    ))
    monkeypatch.setattr(refresh, "AsyncSessionLocal", factory)
    monkeypatch.setattr(refresh, "get_release_times", AsyncMock(return_value={10: exact, 20: None}))
    store = AsyncMock(return_value=steam.SteamStoreGame("Date only", "15 Jan, 2027", True))
    monkeypatch.setattr(refresh, "get_store_game", store)
    save = AsyncMock()
    monkeypatch.setattr(refresh, "_save", save)

    assert await refresh.refresh_release_dates() == 0
    assert store.await_count == 1
    save.assert_any_await(10, urls[10], {"steam_release_date": date(2027, 1, 14), "steam_release_at": exact})
    save.assert_any_await(20, urls[20], {
        "steam_release_date": date(2027, 1, 15), "steam_release_at": None,
        "steam_release_label": "15 Jan, 2027",
    })
    assert save.await_count == 2


def test_release_filter_and_schedule_use_steam_dates_first():
    expression = str(effective_release_date().compile(dialect=postgresql.dialect()))
    assert expression == (
        "coalesce(CAST(game_metadata_igdb.steam_release_date AS TIMESTAMP WITHOUT TIME ZONE), "
        "game_metadata_igdb.release_date)"
    )
    assert data_sync.REFRESH_STEAM_RELEASE_DATES.interval == data_sync.UPDATE_DATES.interval
    assert data_sync.REFRESH_STEAM_RELEASE_DATES.strict_interval
