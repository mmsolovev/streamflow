from __future__ import annotations

"""
Orchestrator: storage/*.json -> database + enrichment.

Pipeline order:
- ingest: read twitchtracker JSON files
- load: sync streams and game stats
- load: recompute streams_count
- ingest/load: sync stream VOD URLs from Twitch API
- ingest/load: enrich games from HLTB + IGDB
"""

import asyncio
import json
from pathlib import Path
from typing import Any

import aiohttp

import config.settings as settings
from database.db import AsyncSessionLocal
from database.models import Game, Stream, StreamGame, StreamRecording
from pipeline.ingest.twitch_api import TwitchTokenExpiredError, fetch_user_id, fetch_vods
from pipeline.ingest.twitchtracker_parser import load_games_json, load_streams_json
from pipeline.load.load_game_stats import sync_game_stats, update_streams_count
from pipeline.orchestrator.catalog_import import run_import
from pipeline.orchestrator.catalog_enrichment import prepare
from pipeline.load.load_streams import sync_streams
from services.stream_tags import sync_many as sync_stream_tags
from services import recording_service
from sqlalchemy import select


def _default_project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _cache_path(project_root: Path) -> Path:
    return project_root / "storage" / "cache" / "import_json_to_db_enrich_cache.json"


def _log(message: str) -> None:
    print(message, flush=True)


def _load_cache(path: Path) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.stat().st_size == 0:
        return {"hltb": {}, "igdb": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("hltb", {})
    data.setdefault("igdb", {})
    return data


def _save_cache(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


async def _fetch_vods():
    if not (settings.CLIENT_ID and settings.TWITCH_ACCESS_TOKEN and settings.TWITCH_PRIMARY_CHANNEL):
        print("Skipping VOD sync: missing CLIENT_ID/TWITCH_ACCESS_TOKEN/TWITCH_PRIMARY_CHANNEL.")
        return None

    from services.token_service import try_refresh_token

    timeout = aiohttp.ClientTimeout(total=30)
    async with aiohttp.ClientSession(timeout=timeout) as http:
        try:
            user_id = await fetch_user_id(
                http,
                client_id=settings.CLIENT_ID,
                access_token=settings.TWITCH_ACCESS_TOKEN,
                channel_login=settings.TWITCH_PRIMARY_CHANNEL,
            )
        except TwitchTokenExpiredError:
            new_token = await try_refresh_token()
            if not new_token:
                print("Skipping VOD sync: token refresh failed.")
                return None
            settings.TWITCH_ACCESS_TOKEN = new_token
            user_id = await fetch_user_id(
                http,
                client_id=settings.CLIENT_ID,
                access_token=new_token,
                channel_login=settings.TWITCH_PRIMARY_CHANNEL,
            )

        vods = await fetch_vods(
            http,
            client_id=settings.CLIENT_ID,
            access_token=settings.TWITCH_ACCESS_TOKEN,
            user_id=user_id,
            strict_status=True,
        )

    return vods


async def _sync_vods(session, vods, *, only_stream_ids: set[int] | None = None) -> tuple[int, int]:
    from pipeline.transform.streams_transform import build_vods_index, is_match, pick_vod_candidates, StreamForVodMatch

    if vods is None:
        return (0, 0)
    vod_urls = {str(v.get("url") or "").strip() for v in vods}
    vod_urls.discard("")
    vod_video_ids = {str(v.get("id") or "").strip() for v in vods}
    vod_video_ids.discard("")
    vods_by_date = build_vods_index(vods)

    if only_stream_ids:
        ids = [int(i) for i in only_stream_ids if int(i) > 0]
        if not ids:
            return (0, 0)

    q = select(Stream)
    if only_stream_ids:
        q = q.where(Stream.id.in_(list(only_stream_ids)))
    result = await session.execute(q)
    streams = result.scalars().all()

    # Точное совпадение по broadcast id: записей у стрима может быть
    # несколько (реконнекты), поэтому не полагаемся на «одна запись».
    vods_by_broadcast: dict[str, dict] = {}
    for vod in vods:
        broadcast = str(vod.get("stream_id") or "").strip()
        if broadcast and broadcast != "0":
            vods_by_broadcast[broadcast] = vod

    streams_by_external = {
        str(stream.external_id): stream for stream in streams if stream.external_id
    }

    matched = 0
    used_vod_ids: set[str] = set()
    for broadcast, vod in vods_by_broadcast.items():
        stream = streams_by_external.get(broadcast)
        if stream is None:
            continue
        recording = await recording_service.upsert_from_vod(
            session, stream_id=int(stream.id), vod=vod
        )
        if recording is None:
            continue
        matched += 1
        vod_id = str(vod.get("id") or "").strip()
        if vod_id:
            used_vod_ids.add(vod_id)

    # Fallback по времени — только для стримов без записи (legacy-строки).
    recorded = set(await session.scalars(
        select(StreamRecording.stream_id).where(
            StreamRecording.stream_id.in_([stream.id for stream in streams]),
            StreamRecording.source == recording_service.DEFAULT_SOURCE,
            StreamRecording.url != "",
        ).distinct()
    ))
    for stream in streams:
        if not stream.started_at or stream.id in recorded:
            continue

        stream_view = StreamForVodMatch(
            id=int(stream.id), date=stream.started_at, title=stream.title
        )
        candidates = pick_vod_candidates(
            vods_by_date=vods_by_date, stream_date=stream.started_at.date()
        )
        for vod in candidates:
            vod_id = str(vod.get("id") or "").strip()
            if vod_id and vod_id in used_vod_ids:
                continue
            if not is_match(stream_view, vod):
                continue
            recording = await recording_service.upsert_from_vod(
                session, stream_id=int(stream.id), vod=vod
            )
            if recording is None:
                continue
            matched += 1
            if vod_id:
                used_vod_ids.add(vod_id)
            break

    # Оставить только записи из полного актуального Twitch-архива.
    changed = await recording_service.mark_missing_unavailable(
        session,
        keep_urls=vod_urls,
        keep_video_ids=vod_video_ids,
    )

    return (changed, matched)


async def run() -> int:
    return await run_import(_import)


async def _import(reservation):
    from services.token_service import ensure_valid_token

    try:
        new_token = await ensure_valid_token()
        settings.TWITCH_ACCESS_TOKEN = new_token
    except RuntimeError as exc:
        _log(f"Token validation failed: {exc}")
        return 1

    root = _default_project_root()
    streams_json = root / "storage" / "streams.json"
    games_json = root / "storage" / "games.json"
    cache_path = _cache_path(root)
    cache = _load_cache(cache_path)

    _log("Loading JSON files...")
    streams_data = load_streams_json(streams_json)
    games_data = load_games_json(games_json)
    _log(f"Loaded streams: {len(streams_data)}, games: {len(games_data)}")

    names = {row.name for row in games_data}
    names.update(name for row in streams_data for name in row.games or [])
    prepared = await prepare(names, cache=cache, reservation=reservation)
    vods = await _fetch_vods()

    async with AsyncSessionLocal() as session:
        if not await reservation.begin_write(session):
            _log("Another catalog import is running. Retry after it finishes.")
            return 1
        game_result = await session.execute(select(Game))
        all_games = game_result.scalars().all()
        game_cache = {game.name: game for game in all_games}
        known_game_ids = {int(game.id) for game in game_cache.values() if game.id is not None}

        eid_result = await session.execute(
            select(Stream.external_id).where(Stream.external_id.isnot(None))
        )
        existing_stream_external_ids = {str(row[0]) for row in eid_result.all() if row[0]}

        _log("Syncing streams...")
        stream_stats = await sync_streams(
            session, streams_data, game_cache,
            prune_missing=True, sync_participants_from_title=True,
        )
        _log("Syncing game stats...")
        game_stats = await sync_game_stats(session, games_data, game_cache, prune_missing=True)
        _log("Updating streams_count...")
        streams_count_updated = await update_streams_count(session)

        current_game_ids = {int(game.id) for game in game_cache.values() if game.id is not None}
        added_game_ids = current_game_ids - known_game_ids
        incoming_stream_external_ids = {row.date.isoformat() for row in streams_data}
        added_stream_external_ids = incoming_stream_external_ids - existing_stream_external_ids

        sid_result = await session.execute(
            select(Stream.id).where(Stream.external_id.in_(list(added_stream_external_ids)))
        )
        added_stream_ids = {int(row[0]) for row in sid_result.all() if row[0] is not None}

        _log(f"New entities in this run -> games: {len(added_game_ids)}, streams: {len(added_stream_ids)}")

        _log("Syncing VOD URLs...")
        vod_changed, vod_matched = await _sync_vods(session, vods, only_stream_ids=added_stream_ids)
        _log("Enriching games metadata (HLTB + IGDB)...")
        games_updated, games_fields_updated, hltb_calls, igdb_calls = await prepared.apply(
            session, game_cache, added_game_ids,
        )

        # The first import creates the stream/game link before IGDB metadata
        # is fetched. Rebuild stream tags after enrichment so a new game's
        # genres are copied to every stream that contains that game.
        if added_game_ids:
            tagged_streams = await session.execute(
                select(StreamGame.stream_id).distinct()
                .where(StreamGame.game_id.in_(list(added_game_ids)))
            )
            await sync_stream_tags(session, tagged_streams.scalars().all())

        _log("Committing transaction...")
        await session.commit()
        _save_cache(cache_path, cache)

        _log("JSON import to DB:")
        _log(f"Streams -> added: {stream_stats.added}, updated: {stream_stats.updated}, unchanged: {stream_stats.unchanged}, deleted: {stream_stats.deleted}")
        _log(f"Game stats -> added: {game_stats.added}, updated: {game_stats.updated}, unchanged: {game_stats.unchanged}, deleted: {game_stats.deleted}, TT divergences: {game_stats.divergences}")
        _log(f"GameStats.streams_count updated rows: {streams_count_updated}")
        _log("Post-import enrichment:")
        _log(f"VOD sync -> stale/availability changes: {vod_changed}, matched new: {vod_matched}")
        _log(f"Games metadata -> updated games: {games_updated}, updated fields: {games_fields_updated}, hltb calls: {hltb_calls}, igdb calls: {igdb_calls}")
        _log("Done!")
        return 0


def main() -> None:
    raise SystemExit(asyncio.run(run()))


if __name__ == "__main__":
    main()
