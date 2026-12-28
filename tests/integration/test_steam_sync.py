from unittest.mock import AsyncMock

from sqlalchemy import select

from backend.repositories._shared import game_recommenders
from database.models import Game, GameMetadataIGDB
from pipeline.ingest.igdb_api import _metadata_from_payload
from pipeline.orchestrator import refresh_steam_metadata, sync_wishlist
from services.steam_service import SteamReviews, SteamStoreGame


async def test_steam_wishlist_reuses_import_and_ignores_duplicates(pg_sessions, monkeypatch):
    monkeypatch.setattr(sync_wishlist.settings, "STEAM_ACCOUNT_ID", "76561198123258445")
    wishlist = AsyncMock(return_value=(440, 620))
    monkeypatch.setattr(sync_wishlist, "get_wishlist", wishlist)
    lookup = AsyncMock(return_value=SteamStoreGame("Portal 2", "19 Apr, 2011", False))
    monkeypatch.setattr(sync_wishlist, "get_store_game", lookup)
    monkeypatch.setattr(sync_wishlist, "fetch_recommendation_metadata", AsyncMock(
        return_value=_metadata_from_payload({
            "id": 620, "name": "Portal 2",
            "websites": [{"url": "https://store.steampowered.com/app/620/"}],
        }),
    ))
    async with pg_sessions.begin() as db:
        db.add(Game(id=100, name="Team Fortress 2"))
        await db.flush()
        db.add(GameMetadataIGDB(game_id=100, igdb_id="440", steam_url="https://store.steampowered.com/app/440/"))

    assert await sync_wishlist._sync_steam() == 0
    assert await sync_wishlist._sync_steam() == 0

    assert wishlist.await_count == 2
    lookup.assert_awaited_once()
    assert lookup.await_args.args[1] == 620
    async with pg_sessions() as db:
        games = {game.name: game.id for game in await db.scalars(select(Game))}
        assert set(games) == {"Team Fortress 2", "Portal 2"}
        recommenders = await game_recommenders(db, games["Portal 2"])
        assert [entry for entry in recommenders if entry["user_login"] == "tabula"] == [{
            "user_login": "tabula",
            "display_name": "Tabula",
            "recommendation_note": "В списке желаемого Steam",
        }]


async def test_steam_metadata_persists_labeled_release_and_review_count(pg_sessions, monkeypatch):
    store = AsyncMock(return_value=SteamStoreGame("Portal 2", "19 Apr, 2011", False))
    monkeypatch.setattr(refresh_steam_metadata, "get_store_game", store)
    monkeypatch.setattr(refresh_steam_metadata, "get_reviews", AsyncMock(return_value=SteamReviews(8, 10)))
    async with pg_sessions.begin() as db:
        db.add(Game(id=1, name="Portal 2"))
        await db.flush()
        db.add(GameMetadataIGDB(game_id=1, igdb_id="620", steam_url="https://store.steampowered.com/app/620/"))

    assert await refresh_steam_metadata.refresh() == 0
    assert await refresh_steam_metadata.refresh() == 0

    store.assert_awaited_once()
    async with pg_sessions() as db:
        row = await db.get(GameMetadataIGDB, 1)
        assert (row.steam_release_label, row.steam_score, row.steam_review_count) == ("19 Apr, 2011", 80, 10)
