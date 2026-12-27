"""
Orchestrates the import of upcoming game releases from IGDB into recommendations.
"""

import argparse
import asyncio
from functools import partial
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from database.db import AsyncSessionLocal
from database.models import Game, GameMetadataIGDB
from pipeline.transform.igdb_transform import parse_igdb_score
from pipeline.ingest.igdb_api import ingest_top_upcoming_games
from pipeline.load.load_recommendations import (
    create_game_with_igdb,
    add_upcoming_release_note,
    find_game_by_normalized_name,
)
from pipeline.load.load_games import adopt_game_name
from pipeline.orchestrator.catalog_import import run_import
from pipeline.transform.recommendations_transform import normalize_recommendation_name
from utils.logger import get_logger


async def _run(*, scheduled=False):
    return await run_import(partial(_import, scheduled=scheduled))


async def _import(reservation, *, scheduled=False):
    logger = get_logger("orchestrator.import_igdb_releases")

    logger.info("Starting IGDB upcoming games import...")

    options = {"strict": True} if scheduled else {}
    games_meta = await ingest_top_upcoming_games(limit=15, **options)
    if not games_meta:
        logger.info("No upcoming games returned from IGDB.")
        return

    async with AsyncSessionLocal() as session:
        if not await reservation.begin_write(session):
            logger.warning("Another catalog import is running. Retry after it finishes.")
            return 1
        added_count = 0
        updated_count = 0

        for meta in games_meta:
            normalized = normalize_recommendation_name(meta.title)
            if not meta.title or not normalized:
                continue
            if scheduled and await session.scalar(
                select(GameMetadataIGDB.game_id).where(GameMetadataIGDB.igdb_id == meta.source_game_id)
            ) is not None:
                continue

            existing = await find_game_by_normalized_name(session, normalized)
            if not existing:
                # Fallback: try to find by normalized game name
                res = await session.execute(
                    select(Game).where(Game.name == meta.title)
                )
                existing = res.scalar_one_or_none()
                if not existing:
                    res = await session.execute(
                        select(Game).where(Game.name.ilike(meta.title))
                    )
                    existing = res.scalar_one_or_none()

            if not existing:
                try:
                    # A unique-key race rolls back only this release, preserving the import lock.
                    async with session.begin_nested():
                        game = await create_game_with_igdb(
                            session,
                            name=meta.title,
                            igdb_id=meta.source_game_id,
                            release_date=meta.release_date,
                            steam_url=meta.steam_url,
                            igdb_score=parse_igdb_score(meta.rating_text),
                            description_en=meta.description_short,
                            cover_url=meta.cover_url,
                            raw_payload=meta.source_payload,
                        )
                        # create_game_with_igdb already links genres and platforms.
                        await add_upcoming_release_note(session, game.id)
                    added_count += 1
                    continue
                except IntegrityError:
                    existing = await find_game_by_normalized_name(session, normalized)
                    if not existing:
                        existing = await session.scalar(select(Game).where(Game.name == meta.title))
                    if not existing:
                        logger.warning("Conflicting IGDB release skipped: %s", meta.title)
                        continue

            if scheduled:
                continue
            try:
                async with session.begin_nested():
                    await adopt_game_name(session, existing, meta.title, source="igdb")
                updated_count += 1
            except IntegrityError:
                logger.warning("Conflicting game name skipped: %s", meta.title)

        if added_count > 0 or updated_count > 0:
            await session.commit()
            if added_count > 0 and updated_count > 0:
                logger.info(f"Successfully imported {added_count} new upcoming games from IGDB and updated {updated_count} existing ones.")
            elif added_count > 0:
                logger.info(f"Successfully imported {added_count} new upcoming games from IGDB.")
            else:
                logger.info(f"Updated {updated_count} existing upcoming games from IGDB.")
        else:
            logger.info("No new upcoming games to import from IGDB.")


def import_igdb_releases():
    return asyncio.run(_run())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scheduled", action="store_true", help="add new releases and preserve existing entries")
    raise SystemExit(asyncio.run(_run(scheduled=parser.parse_args().scheduled)))


if __name__ == "__main__":
    main()
