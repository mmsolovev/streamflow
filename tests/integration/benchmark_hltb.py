"""Optional PostgreSQL benchmark. No HLTB or IGDB requests."""
import gc
import tracemalloc
from statistics import median
from time import perf_counter

from sqlalchemy import insert, select
from sqlalchemy.orm import selectinload

from database.models import Game, GameAlias, GameMetadataHLTB
from pipeline.transform.recommendations_transform import normalize_recommendation_name
from services.hltb_service import _canonicalize, _find_game


async def test_canonical_fallback(pg_sessions):
    count = 10_000
    async with pg_sessions() as session:
        await session.execute(insert(Game), [{"name": f"Game {i} Two"} for i in range(count)])
        ids = list(await session.scalars(select(Game.id)))
        await session.execute(insert(GameMetadataHLTB), [
            {"game_id": i, "hltb_main_story": 10.0} for i in ids
        ])
        await session.commit()

    async def old_find_game(query):
        async with pg_sessions() as db:
            stmt = select(Game).options(selectinload(Game.hltb_metadata))
            exact = await db.execute(stmt.outerjoin(GameAlias, GameAlias.game_id == Game.id).where(
                (Game.name == query) | (GameAlias.normalized_alias == normalize_recommendation_name(query))
            ).limit(1))
            assert exact.scalars().first() is None
            games = (await db.execute(stmt)).scalars().all()
            key = _canonicalize(query)
            matches = [game for game in games if _canonicalize(game.name) == key]
            return min(matches, key=lambda game: (game.hltb_metadata is None, game.id))

    for lookup in (old_find_game, _find_game):
        elapsed = []
        for _ in range(4):
            gc.collect()
            start = perf_counter()
            game = await lookup("Game 42 II")
            elapsed.append((perf_counter() - start) * 1000)
            assert game.name == "Game 42 Two" and game.hltb_metadata.hltb_main_story == 10
        gc.collect()
        tracemalloc.start()
        try:
            await lookup("Game 42 II")
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        print(f"{lookup.__name__}: {median(elapsed[1:]):.1f} ms, peak Python {peak / 2**20:.2f} MiB")
