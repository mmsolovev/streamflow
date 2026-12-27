"""Small repeatable catalog shared by the local providers and ETL."""
from hashlib import sha256
from types import SimpleNamespace

from sqlalchemy import select

from database.db import AsyncSessionLocal
from database.models import Game, GameMetadataHLTB, GameMetadataIGDB, GameStats
from pipeline.delivery.sheets_games import _build_game_row, _build_games_dataset, _finalize_game_row_formulas
from pipeline.ingest.igdb_api import _metadata_from_payload
from pipeline.load.load_game_meta import apply_hltb_patch
from pipeline.load.load_recommendations import create_game_with_igdb
from pipeline.orchestrator.catalog_import import Reservation
from services.game_metadata_service import _upsert_twitch_category
from services.hltb_service import _build_hltb_patch

TITLES = {"880001": "Архипелаг ветров", "880002": "Часовщик орбиты", "880003": "Почта маяка"}


def number(name):
    return 1000000 + int(sha256(name.strip().casefold().encode()).hexdigest()[:10], 16) % 90000000


def metadata(name, key=None):
    key = key or next((k for k, v in TITLES.items() if v.casefold() == name.casefold()), str(number(name)))
    return _metadata_from_payload({
        "id": key, "name": name, "summary": f"A local adventure in {name}.",
        "first_release_date": 1893456000, "rating": 84,
        "genres": [{"name": "Adventure"}], "platforms": [{"name": "PC"}],
    })


def entry(name, key=None):
    hours = 4 + number(name) % 21
    return SimpleNamespace(game_id=key or number(name), game_name=name, main_story=hours,
                           main_extra=hours + 2, all_styles=hours + 3, completionist=hours + 8,
                           coop_time=0, mp_time=0, review_score=85)


class CatalogBusy(Exception):
    pass


async def import_games(call):
    lease = Reservation()
    if not await lease.acquire():
        raise CatalogBusy
    try:
        # Simulate one batch per provider, without holding a database connection.
        await call("twitch", "Категории")
        categories = [(f"demo-{key}", key, title) for key, title in TITLES.items()]
        await call("igdb", "Карточки игр")
        games = [metadata(title, key) for _, key, title in categories]
        await call("hltb", "Длительность")
        times = [_build_hltb_patch(entry(game.title)) for game in games]
        await call("gpt", "Описания")
        descriptions = [f"В игре «{game.title}» вы исследуете острова и собираете старые карты." for game in games]
        added = 0
        links = []
        async with AsyncSessionLocal() as db:
            if not await lease.begin_write(db):
                raise CatalogBusy
            for (category, key, title), meta, patch, description in zip(categories, games, times, descriptions):
                game = await db.scalar(select(Game).join(GameMetadataIGDB).where(GameMetadataIGDB.igdb_id == key))
                if game and game.name != title:
                    raise CatalogBusy
                if not game:
                    if await db.scalar(select(Game.id).where(Game.name == title)):
                        raise CatalogBusy
                    game = await create_game_with_igdb(
                        db, name=title, igdb_id=key, release_date=meta.release_date,
                        description_en=meta.description_short, description_ru=description,
                        raw_payload=meta.source_payload,
                    )
                    added += 1
                if not await _upsert_twitch_category(db, category_id=category, game=game,
                                                     category_name=title, source="sandbox"):
                    raise CatalogBusy
                if not await db.get(GameMetadataHLTB, game.id):
                    await apply_hltb_patch(db, game_id=game.id, patch=patch)
                links.append(dict(id=game.id, title=game.name))
            await db.commit()
        return links, f"Добавлено игр — {added}. Уже в каталоге — {len(games) - added}."
    finally:
        await lease.release()


async def sheet_rows():
    # Bound the preview even in the large profile. Use the game's real ranking and row format.
    async with AsyncSessionLocal() as db:
        rows = await db.execute(
            select(Game.name, GameStats.last_stream, GameStats.streams_count, GameStats.duration_minutes,
                   GameMetadataHLTB.hltb_all_styles, GameMetadataIGDB.steam_url)
            .outerjoin(GameStats, GameStats.game_id == Game.id)
            .outerjoin(GameMetadataHLTB, GameMetadataHLTB.game_id == Game.id)
            .outerjoin(GameMetadataIGDB, GameMetadataIGDB.game_id == Game.id)
            .order_by(GameMetadataIGDB.igdb_id.in_(list(TITLES)).desc().nulls_last(),
                      GameStats.last_stream.desc().nulls_last(), Game.id.desc()).limit(20)
        )
        data = [dict(row, liked=False, completed=False, tags="") for row in rows.mappings()]
    return _finalize_game_row_formulas([_build_game_row(game) for game in _build_games_dataset(data)])
