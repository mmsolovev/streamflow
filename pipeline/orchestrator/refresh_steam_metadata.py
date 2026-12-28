"""Refresh Steam release labels and reviews for linked catalog games."""

import argparse
import asyncio
from datetime import UTC, date, datetime, timedelta
from itertools import batched
import logging
import re
from zoneinfo import ZoneInfo

import aiohttp
from sqlalchemy import or_, select, update

from database.db import AsyncSessionLocal
from database.models import GameMetadataIGDB
from services.steam_service import SteamServiceError, get_release_times, get_reviews, get_store_game


log = logging.getLogger(__name__)
BATCH_SIZE = 12
REFRESH_AFTER = timedelta(days=7)
RELEASE_LOOKBACK = timedelta(days=30)
RELEASE_BATCH_SIZE = 40
MOSCOW = ZoneInfo("Europe/Moscow")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
STEAM_APP_URL = r"^https?://store[.]steampowered[.]com/app/([0-9]+)(?:[/#?]|$)"


def release_date_values(release_at: datetime | None, label: str | None) -> dict:
    if release_at is not None:
        day = release_at.astimezone(MOSCOW).date()
    else:
        day = None
        match = re.fullmatch(r"(?:(\d{1,2}) ([A-Za-z]{3})|([A-Za-z]{3}) (\d{1,2})),? (\d{4})", label or "")
        if match:
            try:
                day = date(int(match[5]), MONTHS.index(match[2] or match[3]) + 1, int(match[1] or match[4]))
            except ValueError:
                pass
    return {"steam_release_date": day, "steam_release_at": release_at}


def _needs_daily_release_check(now):
    cutoff = now - RELEASE_LOOKBACK
    return or_(
        GameMetadataIGDB.release_date >= cutoff,
        GameMetadataIGDB.steam_release_date >= cutoff.date(),
        GameMetadataIGDB.release_date.is_(None) & GameMetadataIGDB.steam_release_date.is_(None),
    )


async def _save(game_id, url, values):
    async with AsyncSessionLocal.begin() as session:
        await session.execute(
            update(GameMetadataIGDB)
            .where(GameMetadataIGDB.game_id == game_id, GameMetadataIGDB.steam_url == url)
            .values(**values)
        )


async def refresh_release_dates() -> int:
    now = datetime.now(UTC).replace(tzinfo=None)
    async with AsyncSessionLocal() as session:
        rows = (await session.execute(
            select(GameMetadataIGDB.game_id, GameMetadataIGDB.steam_url)
            .where(
                GameMetadataIGDB.steam_url.bool_op("~")(STEAM_APP_URL),
                _needs_daily_release_check(now),
            )
            .order_by(GameMetadataIGDB.game_id)
        )).all()

    failed = False
    async with aiohttp.ClientSession() as http:
        for batch in batched(rows, RELEASE_BATCH_SIZE):
            app_ids = tuple(dict.fromkeys(int(re.match(STEAM_APP_URL, url)[1]) for _, url in batch))
            try:
                release_times = await get_release_times(http, app_ids)
            except SteamServiceError as exc:
                log.warning("Steam release refresh interrupted: %s", exc)
                return 1
            for game_id, url in batch:
                app_id = int(re.match(STEAM_APP_URL, url)[1])
                if app_id not in release_times:
                    continue
                release_at = release_times[app_id]
                label = None
                if release_at is None:
                    try:
                        game = await get_store_game(http, app_id)
                    except SteamServiceError as exc:
                        log.warning("Date-only Steam refresh failed for app %s: %s", app_id, exc)
                        if exc.status == 429:
                            return 1
                        failed = True
                        continue
                    if game is None:
                        continue
                    label = game.release_label
                values = release_date_values(release_at, label)
                if release_at is None:
                    values["steam_release_label"] = label
                await _save(game_id, url, values)
    return int(failed)


async def refresh() -> int:
    now = datetime.now(UTC).replace(tzinfo=None)
    async with AsyncSessionLocal() as session:
        rows = (await session.execute(
            select(
                GameMetadataIGDB.game_id, GameMetadataIGDB.steam_url,
                _needs_daily_release_check(now).label("daily_release_check"),
            )
            .where(
                GameMetadataIGDB.steam_url.bool_op("~")(STEAM_APP_URL),
                or_(
                    GameMetadataIGDB.steam_synced_at.is_(None),
                    GameMetadataIGDB.steam_synced_at < now - REFRESH_AFTER,
                ),
            )
            .order_by(GameMetadataIGDB.steam_synced_at.asc().nulls_first(), GameMetadataIGDB.game_id)
            .limit(BATCH_SIZE)
        )).all()

    async with aiohttp.ClientSession() as http:
        failed = False
        archived_ids = tuple(dict.fromkeys(
            int(re.match(STEAM_APP_URL, url)[1])
            for _, url, daily_release_check in rows if not daily_release_check
        ))
        try:
            release_times = await get_release_times(http, archived_ids)
        except SteamServiceError as exc:
            log.warning("Steam historical release times unavailable: %s", exc)
            release_times = {}

        for game_id, url, daily_release_check in rows:
            app_id = int(re.match(STEAM_APP_URL, url)[1])
            values = {"steam_synced_at": now}
            try:
                game = await get_store_game(http, app_id)
                if game is not None:
                    reviews = await get_reviews(http, app_id)
                    values.update(
                        steam_release_label=game.release_label,
                        steam_review_count=reviews.total,
                        steam_score=reviews.score,
                    )
                    if not daily_release_check and app_id in release_times:
                        values.update(release_date_values(release_times[app_id], game.release_label))
            except SteamServiceError as exc:
                log.warning("Steam metadata refresh failed for app %s: %s", app_id, exc)
                if exc.status == 429:
                    return 1
                failed = True
                continue
            await _save(game_id, url, values)
    return int(failed)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-dates", action="store_true", help="Refresh upcoming and recent Steam release dates")
    run = refresh_release_dates if parser.parse_args().release_dates else refresh
    raise SystemExit(asyncio.run(run()))
