from __future__ import annotations

"""
Orchestrator to update release dates for upcoming games.
"""

import argparse
import asyncio
from datetime import timedelta
from functools import partial
import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from database.db import AsyncSessionLocal
from pipeline.ingest.igdb_api import fetch_games_by_ids
from sqlalchemy import select, update

from database.models import Game, GameMetadataIGDB
from pipeline.orchestrator.catalog_import import run_import
from utils.time_utils import utc_now_naive
from pipeline.transform.igdb_transform import parse_release_date
from utils.logger import get_logger


async def _run(*, scheduled=False):
    return await run_import(partial(_import, scheduled=scheduled))


async def _import(reservation, *, scheduled=False):
    logger = get_logger("release_dates_updater")
    logger.info("Starting release dates update for upcoming games...")

    cutoff = utc_now_naive() - timedelta(days=30 if scheduled else 0)
    query = select(
        GameMetadataIGDB.game_id, GameMetadataIGDB.igdb_id, GameMetadataIGDB.release_date,
    ).where(GameMetadataIGDB.release_date > cutoff).order_by(GameMetadataIGDB.game_id)
    async with AsyncSessionLocal() as session:
        candidates = (await session.execute(query)).all()
    if not candidates:
        logger.info("No upcoming games found.")
        return

    # Don't hold a transaction while IGDB responds. An editor may remap a game meanwhile.
    options = {"strict": True} if scheduled else {}
    games = await fetch_games_by_ids([row.igdb_id for row in candidates], **options)
    by_id = {str(game["id"]): game for game in games or [] if game.get("id")}
    if not by_id:
        return
    original = {row.game_id: (row.igdb_id, row.release_date) for row in candidates}
    async with AsyncSessionLocal() as session:
        if not await reservation.begin_write(session):
            logger.warning("Catalog import or aggregation running. Retry after it finishes.")
            return 1
        rows = await session.execute(query.add_columns(GameMetadataIGDB.igdb_name).with_for_update())
        changed = []
        for row in rows:
            if original.get(row.game_id) != (row.igdb_id, row.release_date):
                continue
            game = by_id.get(row.igdb_id)
            if not game:
                continue
            date, _ = parse_release_date(game.get("first_release_date"))
            patch = {}
            if date and date != row.release_date:
                patch["release_date"] = date
            if game.get("name") and not row.igdb_name:
                patch["igdb_name"] = game["name"]
            if patch:
                changed.append({"game_id": row.game_id, **patch})

        if changed:
            await session.execute(update(GameMetadataIGDB), changed)
            await session.execute(update(Game).where(
                Game.id.in_([row["game_id"] for row in changed])
            ).values(updated_at=utc_now_naive()))
            await session.commit()
        logger.info("Updated release dates for %s games.", len(changed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scheduled", action="store_true", help="also check dates from the last 30 days")
    raise SystemExit(asyncio.run(_run(scheduled=parser.parse_args().scheduled)))


if __name__ == "__main__":
    main()
