"""Plan, fetch without a PostgreSQL connection, then apply inside the import."""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from functools import partial

from sqlalchemy import select

from database.db import AsyncSessionLocal
from database.models import Game, GameAlias
from pipeline.ingest.hltb_client import search_best
from services import hltb_workers
from pipeline.ingest.igdb_api import fetch_igdb_metadata
from pipeline.load.load_game_meta import (
    EnrichmentCandidate, select_igdb_enrichment_candidates, store_enrichment,
)

SKIP_GAMES = {
    "irl", "just chatting", "asmr", "mukbang", "hot tub", "beach", "pools",
    "talk shows", "science & technology", "food & drink", "fitness", "travel",
    "outdoors", "art", "music", "dance",
}


def _key(name):
    return " ".join(name.casefold().split())


async def _plan(names, *, new_only):
    """Match existing names first, then aliases, like get_or_create_game."""
    requested = {name.strip() for name in names if name and name.strip()}
    if not requested:
        return []
    async with AsyncSessionLocal() as db:
        existing = dict((await db.execute(select(Game.name, Game.id).order_by(Game.id))).all())
        folded = {}
        for name, game_id in existing.items():
            folded.setdefault(name.lower(), game_id)
        unknown = {name.lower() for name in requested if name.lower() not in folded}
        if unknown:
            aliases = await db.execute(
                select(GameAlias.normalized_alias, GameAlias.game_id)
                .where(GameAlias.normalized_alias.in_(unknown)).order_by(GameAlias.game_id)
            )
            for alias, game_id in aliases:
                folded.setdefault(alias, game_id)
        ids = set()
        new = {}
        for name in sorted(requested):
            game_id = existing.get(name) or folded.get(name.lower())
            if game_id is not None:
                ids.add(game_id)
            else:
                new.setdefault(name.lower(), EnrichmentCandidate(0, name, False, False))
        candidates = [] if new_only else await select_igdb_enrichment_candidates(db, only_game_ids=ids)
    return [*candidates, *new.values()]


def _fresh(entry):
    return isinstance(entry, dict) and time.time() - int(entry.get("updated_at") or 0) < 30 * 86400


@dataclass
class Prepared:
    results: dict = field(default_factory=dict)
    hltb_calls: int = 0
    igdb_calls: int = 0

    async def apply(self, session, game_cache, game_ids):
        # Resolve provisional names against actual IDs created in this transaction.
        games = {game.id: game for game in game_cache.values() if game.id in game_ids}
        updated = fields = 0
        await session.flush()
        for game_id, game in sorted(games.items()):
            item = self.results.get(game_id) or self.results.get(game.name.lower())
            if item is None:
                continue
            candidate, hours, patch = item
            if candidate.game_name.lower() != game.name.lower():
                continue
            changed = await store_enrichment(session, game_id, candidate, hours, patch)
            updated += int(changed > 0)
            fields += changed
        return updated, fields, self.hltb_calls, self.igdb_calls


async def prepare(names, *, cache=None, reservation=None):
    """JSON imports enrich only new games and retain their existing 30-day cache."""
    legacy = cache is not None
    candidates = await _plan(names, new_only=legacy)
    result = Prepared()
    next_hltb = 0
    for index, row in enumerate(candidates, 1):
        if reservation is not None:
            await reservation.renew_if_due()
        name = row.game_name
        key = _key(name)
        if not key or (not legacy and key in SKIP_GAMES):
            continue
        if index == 1 or index % 10 == 0 or index == len(candidates):
            print(f"Games meta enrichment: {index}/{len(candidates)}", flush=True)
        hours = None
        if not row.has_hltb:
            entry = cache["hltb"].get(key) if legacy else None
            if _fresh(entry) and isinstance(entry.get("hltb_hours"), (int, float)):
                hours = float(entry["hltb_hours"])
            else:
                if (delay := next_hltb - time.monotonic()) > 0:
                    await asyncio.sleep(delay)
                try:
                    match = await hltb_workers.lookup(
                        "etl", name, partial(search_best, name, min_similarity=0.6),
                        timeout=20 if legacy else 10,
                    )
                except TimeoutError:
                    match = None
                next_hltb = time.monotonic() + (1.25 if legacy else 1)
                result.hltb_calls += 1
                if match is not None:
                    hours = float(match.hltb_hours)
                if legacy and match is not None:
                    entry = {"hltb_hours": hours, "updated_at": int(time.time())}
                    entry.update(matched_name=match.matched_name, similarity=float(match.similarity))
                    cache["hltb"][key] = entry

        entry = cache["igdb"].get(key) if legacy else None
        # Older cache files may contain a timestamp alone after a provider outage.
        if not _fresh(entry) or not any(k != "updated_at" for k in entry):
            meta = await fetch_igdb_metadata(name)
            result.igdb_calls += 1
            entry = {"updated_at": int(time.time())}
            if meta is not None:
                entry.update(steam_url=meta.steam_url, raw_payload=meta.source_payload)
                if legacy:
                    entry["description_ru"] = meta.genres_text
                else:
                    entry["description_en"] = meta.description_short
            if legacy and meta is not None:
                cache["igdb"][key] = entry
        patch = {k: entry[k] for k in ("steam_url", "description_ru", "description_en", "raw_payload")
                 if entry.get(k)}
        if isinstance(patch.get("raw_payload"), str):
            try:
                patch["raw_payload"] = json.loads(patch["raw_payload"])
            except ValueError:
                patch.pop("raw_payload")
        if hours is not None or patch:
            result.results[row.game_id or name.lower()] = row, hours, patch
    return result
