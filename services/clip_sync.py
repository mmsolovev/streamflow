"""Coordinate clip imports without holding a DB connection during Helix requests."""
import logging
from datetime import datetime, timedelta

import aiohttp

from pipeline.ingest import twitch_clips as helix
from pipeline.ingest.twitch_clips import BROADCASTER_LOGIN, CLIPS_PAGE_SIZE, TWITCH_API, TwitchClipAPIError
from pipeline.load import load_clips as store
from pipeline.load.load_clips import purge_deleted_clips
from services.token_service import ensure_valid_token
from utils.time_utils import utc_now_naive

__all__ = ["TwitchClipAPIError", "purge_deleted_clips", "refresh_clip_metrics", "sync_clips", "sync_clips_window"]

log = logging.getLogger(__name__)


async def _backfill_game_ids(http, headers, *, client_id: str) -> int:
    """For existing clips with game_id IS NULL, fetch game from Twitch API by clip external_id."""
    updated = 0

    clips_to_fix = await store.clips_without_game()

    if not clips_to_fix:
        log.info("No clips with missing game_id")
        return 0

    log.info("Backfilling game_id for %d clips…", len(clips_to_fix))

    # Twitch /clips?id=X returns clip with game_id
    for i in range(0, len(clips_to_fix), CLIPS_PAGE_SIZE):
        batch = clips_to_fix[i : i + CLIPS_PAGE_SIZE]
        params = [("id", c.external_id) for c in batch]

        data = await helix.api_get(
            http, f"{TWITCH_API}/clips", headers, params, client_id=client_id,
        )
        api_clips = {c["id"]: c for c in (data.get("data") or [])}

        # collect game_ids for batch
        twitch_gids = {
            c.get("game_id", "")
            for c in api_clips.values()
            if c.get("game_id")
        }
        game_name_map = await helix.fetch_games(http, headers, twitch_gids, client_id=client_id)

        updated += await store.assign_games(batch, api_clips, game_name_map)

        log.info("Backfill batch %d–%d done", i + 1, min(i + CLIPS_PAGE_SIZE, len(clips_to_fix)))

    log.info("Backfill complete: updated=%d", updated)
    return updated


async def _persist_clip_batch(
    http,
    clips: list[dict],
    *,
    client_id: str,
    headers: dict,
    resolve_games: bool = True,
) -> int:
    """Upsert Twitch metadata for a completed clip query."""
    if not clips:
        return 0

    twitch_game_ids = {
        str(clip.get("game_id") or "")
        for clip in clips
        if clip.get("game_id")
    }
    game_name_map = (
        await helix.fetch_games(
            http,
            headers,
            twitch_game_ids,
            client_id=client_id,
        )
        if resolve_games
        else {}
    )
    return await store.persist_clip_batch(clips, game_name_map)


async def _fetch_and_persist_clip_window(
    http,
    headers: dict,
    broadcaster_id: str,
    started_at: datetime,
    ended_at: datetime,
    *,
    client_id: str,
) -> int:
    clips = await helix.fetch_clips_for_window(
        http,
        headers,
        broadcaster_id,
        started_at,
        ended_at,
        client_id=client_id,
    )
    return await _persist_clip_batch(
        http, clips, client_id=client_id, headers=headers
    )


async def sync_clips_window(started_at: datetime, ended_at: datetime) -> int:
    """Incrementally sync a bounded time window; returns newly inserted clips."""
    from config import settings as app_settings

    if not app_settings.CLIENT_ID or not app_settings.TWITCH_ACCESS_TOKEN:
        raise TwitchClipAPIError("CLIENT_ID or TWITCH_ACCESS_TOKEN is not configured")

    access_token = await ensure_valid_token()
    headers = helix.build_headers(app_settings.CLIENT_ID, access_token)
    timeout = aiohttp.ClientTimeout(total=60)
    async with aiohttp.ClientSession(timeout=timeout) as http:
        channel_login = app_settings.TWITCH_PRIMARY_CHANNEL or BROADCASTER_LOGIN
        broadcaster_id = await helix.resolve_broadcaster_id(
            http,
            headers,
            client_id=app_settings.CLIENT_ID,
            channel_login=channel_login,
        )
        # Keep each Helix range comfortably below Twitch's maximum window.
        inserted = 0
        cursor = started_at
        while cursor < ended_at:
            window_end = min(cursor + timedelta(days=6), ended_at)
            inserted += await _fetch_and_persist_clip_window(
                http,
                headers,
                broadcaster_id,
                cursor,
                window_end,
                client_id=app_settings.CLIENT_ID,
            )
            cursor = window_end
        return inserted


async def refresh_clip_metrics(
    external_ids: list[str], *, return_missing: bool = False
) -> int | tuple[int, set[str]]:
    """Refresh metadata for a bounded list of existing Twitch clips."""
    from config import settings as app_settings

    ids = list(dict.fromkeys(str(value).strip() for value in external_ids if value))
    if not ids:
        return (0, set()) if return_missing else 0
    if not app_settings.CLIENT_ID or not app_settings.TWITCH_ACCESS_TOKEN:
        raise TwitchClipAPIError("CLIENT_ID or TWITCH_ACCESS_TOKEN is not configured")

    access_token = await ensure_valid_token()
    headers = helix.build_headers(app_settings.CLIENT_ID, access_token)
    timeout = aiohttp.ClientTimeout(total=45)
    updated = 0
    missing_seen: set[str] = set()
    checked_at = utc_now_naive()
    async with aiohttp.ClientSession(timeout=timeout) as http:
        for offset in range(0, len(ids), CLIPS_PAGE_SIZE):
            batch = ids[offset : offset + CLIPS_PAGE_SIZE]
            params = [("id", external_id) for external_id in batch]
            data = await helix.api_get(
                http,
                f"{TWITCH_API}/clips",
                headers,
                params,
                client_id=app_settings.CLIENT_ID,
            )
            clips = data.get("data") or []
            if clips:
                await _persist_clip_batch(
                    http,
                    clips,
                    client_id=app_settings.CLIENT_ID,
                    headers=headers,
                    resolve_games=False,
                )
                updated += len(clips)
            # A successful exact-ID response may omit a removed/private clip.
            # Process every batch, not only the last one, and require three
            # successful misses before marking a clip deleted.
            missing_seen.update(await store.record_presence(batch, clips, checked_at))
    return (updated, missing_seen) if return_missing else updated


async def sync_clips():
    from config.settings import CLIENT_ID, TWITCH_ACCESS_TOKEN, TWITCH_PRIMARY_CHANNEL

    if not CLIENT_ID or not TWITCH_ACCESS_TOKEN:
        log.error("CLIENT_ID or TWITCH_ACCESS_TOKEN not set in .env")
        return

    # Refresh token at start to ensure it's valid
    access_token = await ensure_valid_token()
    headers = helix.build_headers(CLIENT_ID, access_token)

    async with aiohttp.ClientSession() as http:
        channel_login = TWITCH_PRIMARY_CHANNEL or BROADCASTER_LOGIN
        broadcaster_id = await helix.resolve_broadcaster_id(
            http,
            headers,
            client_id=CLIENT_ID,
            channel_login=channel_login,
        )
        log.info("Resolved %s → broadcaster_id=%s", channel_login, broadcaster_id)

        # --- Phase 1: fetch clips from Twitch ---
        streams = await store.archive_streams()

        if not streams:
            log.error("No streams found in DB")
            return

        log.info("Loaded %d streams from DB", len(streams))

        clips = await helix.fetch_all_clips_by_streams(
            http, headers, broadcaster_id, streams, client_id=CLIENT_ID,
        )
        log.info("Total unique clips fetched: %d", len(clips))

        if not clips:
            return

        # --- Phase 2: resolve game names ---
        twitch_game_ids = {c.get("game_id", "") for c in clips if c.get("game_id")}
        game_name_map = await helix.fetch_games(http, headers, twitch_game_ids, client_id=CLIENT_ID)
        log.info("Resolved %d game names from Twitch API", len(game_name_map))

        inserted = 0
        for offset in range(0, len(clips), CLIPS_PAGE_SIZE):
            batch = clips[offset : offset + CLIPS_PAGE_SIZE]
            inserted += await store.persist_clip_batch(batch, game_name_map, archive=True)
        log.info("Sync done: inserted=%d", inserted)

        # --- Phase 4: backfill missing game_ids from previous runs ---
        await _backfill_game_ids(http, headers, client_id=CLIENT_ID)
