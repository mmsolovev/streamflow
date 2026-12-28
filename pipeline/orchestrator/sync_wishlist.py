"""
Orchestrates syncing of Steam wishlist entries into game recommendations.

Parses storage/pages/steam_wishlist.html, looks up each game in IGDB,
verifies the Steam URL matches, and creates a game + recommendation.
"""

from __future__ import annotations

import argparse
import asyncio
import re
from pathlib import Path

import aiohttp
from bs4 import BeautifulSoup

from config import settings
from database.db import AsyncSessionLocal
from database.models import GameMetadataIGDB
from sqlalchemy import select
from pipeline.transform.igdb_transform import parse_igdb_score
from pipeline.ingest.igdb_api import fetch_recommendation_metadata
from pipeline.load.load_recommendations import (
    create_game_with_igdb,
    add_recommendation,
    find_game_by_query,
    add_upcoming_release_note,
)
from pipeline.load.load_games import adopt_game_name
from pipeline.orchestrator.catalog_import import run_import
from services.steam_service import SteamServiceError, get_store_game, get_wishlist
from utils.logger import get_logger

WISHLIST_HTML_PATH = Path(__file__).resolve().parent.parent.parent / "storage" / "pages" / "steam_wishlist.html"

TABULA_LOGIN = "tabula"
TABULA_DISPLAY_NAME = "Tabula"


def _extract_app_id(steam_url: str) -> str | None:
    match = re.search(r"/app/(\d+)", steam_url)
    return match.group(1) if match else None


def _is_english_name(name: str) -> bool:
    alpha = [c for c in name if c.isalpha()]
    if not alpha:
        return False
    ascii_count = sum(1 for c in alpha if c.isascii())
    return ascii_count / len(alpha) >= 0.8


def _parse_wishlist_items(html_content: str) -> list[dict]:
    soup = BeautifulSoup(html_content, "html.parser")
    items = []
    seen_app_ids: set[str] = set()
    for link in soup.select("a.pOyXxbQoV38-, a.I8vuMMV-osE-"):
        name = link.get_text(strip=True)
        href = link.get("href", "").strip()
        if not name or not href:
            continue
        app_id = _extract_app_id(href)
        if app_id and app_id in seen_app_ids:
            continue
        if app_id:
            seen_app_ids.add(app_id)
        items.append({
            "name": name,
            "steam_url": href,
            "app_id": app_id,
        })
    return items


def _steam_urls_match(wishlist_steam_url: str | None, igdb_steam_url: str | None) -> bool:
    if not wishlist_steam_url or not igdb_steam_url:
        return False
    wl_app_id = _extract_app_id(wishlist_steam_url)
    igdb_app_id = _extract_app_id(igdb_steam_url)
    return wl_app_id is not None and wl_app_id == igdb_app_id


async def _process_single_game(
    session,
    metadata,
    item: dict,
    logger,
    index: int,
    total: int,
) -> str:
    name = item["name"]
    steam_url = item["steam_url"]
    app_id = item["app_id"]

    logger.info("[%d/%d] Processing: %s (app %s)", index, total, name, app_id or "?")

    if metadata is None:
        logger.warning("[%d/%d] Game not found in IGDB: %s", index, total, name)
        return "skipped (not in IGDB)"

    if not _steam_urls_match(steam_url, metadata.steam_url):
        logger.warning(
            "[%d/%d] Steam URL mismatch for '%s': wishlist app_id=%s, IGDB steam_url=%s",
            index, total, name, app_id, metadata.steam_url,
        )
        return "skipped (Steam URL mismatch)"

    existing = await find_game_by_query(session, metadata.title)
    if existing:
        await adopt_game_name(session, existing, metadata.title, source="igdb")
        logger.info("[%d/%d] Game already exists: %s", index, total, metadata.title)
        return "skipped (already exists)"

    game = await create_game_with_igdb(
        session,
        name=metadata.title,
        igdb_id=metadata.source_game_id,
        release_date=metadata.release_date,
        steam_url=metadata.steam_url,
        igdb_score=parse_igdb_score(metadata.rating_text),
        description_en=metadata.description_short,
        cover_url=metadata.cover_url,
        raw_payload=metadata.source_payload,
    )

    await add_recommendation(
        session, game, TABULA_LOGIN, note="В списке желаемого Steam", display_name=TABULA_DISPLAY_NAME,
    )
    if metadata.source_name == "igdb":
        await add_upcoming_release_note(session, game.id)

    logger.info(
        "[%d/%d] Added: '%s' (IGDB id=%s)",
        index, total, metadata.title, metadata.source_game_id,
    )
    return "added"


async def _sync_all():
    return await run_import(_import)


async def _import(reservation):
    logger = get_logger("orchestrator.sync_wishlist")

    if not WISHLIST_HTML_PATH.exists():
        logger.error("Wishlist HTML file not found: %s", WISHLIST_HTML_PATH)
        return

    logger.info("Reading wishlist: %s", WISHLIST_HTML_PATH)
    html = WISHLIST_HTML_PATH.read_text(encoding="utf-8")
    return await _import_items(reservation, _parse_wishlist_items(html), logger)


async def _import_items(reservation, items, logger):
    logger.info("Found %d games in wishlist", len(items))

    if not items:
        return

    existing_app_ids = await _existing_app_ids()

    pending = []
    skipped_existing = 0
    skipped_non_english = 0
    for item in items:
        if item["app_id"] and item["app_id"] in existing_app_ids:
            skipped_existing += 1
            continue
        if not _is_english_name(item["name"]):
            skipped_non_english += 1
            continue
        pending.append(item)

    logger.info(
        "Pre-filter: %d already in DB, %d non-English, %d pending IGDB lookup",
        skipped_existing, skipped_non_english, len(pending),
    )

    if not pending:
        return

    stats = {"added": 0, "skipped": 0, "errors": 0}

    for idx, item in enumerate(pending, start=1):
        await reservation.renew_if_due()
        try:
            metadata = await fetch_recommendation_metadata(item["name"])
        except Exception:
            logger.exception("IGDB lookup failed for %s", item["name"])
            stats["errors"] += 1
            continue
        async with AsyncSessionLocal() as session:
            if metadata is not None and not await reservation.begin_write(session):
                logger.warning("Catalog busy. Retry the wishlist import later.")
                return 1
            try:
                outcome = await _process_single_game(session, metadata, item, logger, idx, len(pending))
                await session.commit()
            except Exception:
                await session.rollback()
                logger.exception("[%d/%d] Error processing '%s'", idx, len(pending), item["name"])
                stats["errors"] += 1
                continue
            stats["added" if outcome == "added" else "skipped"] += 1

    logger.info(
        "Sync complete: added=%d, skipped=%d, errors=%d",
        stats["added"], stats["skipped"], stats["errors"],
    )
    return int(bool(stats["errors"]))


async def _existing_app_ids():
    async with AsyncSessionLocal() as session:
        urls = await session.scalars(
            select(GameMetadataIGDB.steam_url).where(GameMetadataIGDB.steam_url.is_not(None))
        )
        return {app_id for url in urls if (app_id := _extract_app_id(url))}


async def _sync_steam():
    logger = get_logger("orchestrator.sync_wishlist")
    if not settings.STEAM_ACCOUNT_ID:
        logger.error("STEAM_ACCOUNT_ID is not configured")
        return 1

    items = []
    existing = await _existing_app_ids()
    steam_error = False
    async with aiohttp.ClientSession() as http:
        try:
            app_ids = await get_wishlist(http, settings.STEAM_ACCOUNT_ID)
            for app_id in app_ids:
                if str(app_id) in existing:
                    continue
                game = await get_store_game(http, app_id)
                if game is not None:
                    items.append({
                        "app_id": str(app_id), "name": game.name,
                        "steam_url": f"https://store.steampowered.com/app/{app_id}/",
                    })
        except SteamServiceError as exc:
            logger.warning("Steam wishlist read interrupted: %s", exc)
            steam_error = True

    async def import_items(reservation):
        return await _import_items(reservation, items, logger)

    result = await run_import(import_items) if items else 0
    return int(bool(steam_error or result))


def sync_wishlist():
    return asyncio.run(_sync_all())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steam", action="store_true", help="Read the configured Steam account's wishlist")
    raise SystemExit(asyncio.run(_sync_steam()) if parser.parse_args().steam else sync_wishlist())
