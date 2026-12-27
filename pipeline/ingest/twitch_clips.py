"""Twitch Helix clip pagination, retries and category lookup."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from utils.time_utils import utc_now_naive

if TYPE_CHECKING:
    from database.models import Stream

log = logging.getLogger(__name__)

TWITCH_API = "https://api.twitch.tv/helix"
BROADCASTER_LOGIN = "tabula"
CLIPS_PAGE_SIZE = 100
# Twitch can cap a date-range traversal at roughly 1,000 results. Split a
# dense range before reaching that boundary so pagination cannot hide clips.
CLIP_RANGE_SPLIT_THRESHOLD = 900
GAMES_PAGE_SIZE = 100
RATE_DELAY = 0.7
_broadcaster_id_cache: dict[str, str] = {}


def _to_iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def build_headers(client_id: str, access_token: str) -> dict:
    return {
        "Client-ID": client_id,
        "Authorization": f"Bearer {access_token}",
    }


async def _refresh_token() -> str | None:
    from services.token_service import try_refresh_token
    return await try_refresh_token()


async def api_get(http, url, headers, params, *, client_id: str):
    """Strict GET with bounded retries; failed pages must never look empty."""
    return await _api_get_retry(
        http, url, headers, params, client_id=client_id, retries=0, refreshed=False
    )


class TwitchClipAPIError(RuntimeError):
    pass


async def _api_get_retry(
    http,
    url,
    headers,
    params,
    *,
    client_id: str,
    retries: int,
    refreshed: bool,
):
    await asyncio.sleep(RATE_DELAY)
    async with http.get(url, headers=headers, params=params) as resp:
        if resp.status == 429:
            try:
                retry_after = max(1, int(resp.headers.get("Retry-After", "10")))
            except (TypeError, ValueError):
                retry_after = 10
            if retries >= 5:
                raise TwitchClipAPIError("Twitch rate limit retries exhausted")
            log.warning("Rate limited, sleeping %ds", retry_after)
            await asyncio.sleep(retry_after)
            return await _api_get_retry(
                http,
                url,
                headers,
                params,
                client_id=client_id,
                retries=retries + 1,
                refreshed=refreshed,
            )

        if resp.status == 401:
            if refreshed:
                raise TwitchClipAPIError("Twitch API still returned 401 after token refresh")
            log.warning("Token expired (401), refreshing…")
            new_token = await _refresh_token()
            if new_token:
                headers.clear()
                headers.update(build_headers(client_id, new_token))
                log.info("Token refreshed, retrying request")
                return await _api_get_retry(
                    http,
                    url,
                    headers,
                    params,
                    client_id=client_id,
                    retries=retries + 1,
                    refreshed=True,
                )
            raise TwitchClipAPIError("Twitch token refresh failed")

        if resp.status != 200:
            if resp.status >= 500 and retries < 3:
                await asyncio.sleep(2**retries)
                return await _api_get_retry(
                    http,
                    url,
                    headers,
                    params,
                    client_id=client_id,
                    retries=retries + 1,
                    refreshed=refreshed,
                )
            raise TwitchClipAPIError(f"Twitch API returned HTTP {resp.status} for {url}")
        data = await resp.json()
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise TwitchClipAPIError(f"Twitch API returned invalid payload for {url}")
        return data


async def resolve_broadcaster_id(
    http,
    headers,
    *,
    client_id: str,
    channel_login: str = BROADCASTER_LOGIN,
) -> str:
    cached = _broadcaster_id_cache.get(channel_login.casefold())
    if cached:
        return cached
    data = await api_get(
        http, f"{TWITCH_API}/users", headers, {"login": channel_login},
        client_id=client_id,
    )
    rows = data.get("data") or []
    if not rows:
        raise RuntimeError(f"Broadcaster {channel_login!r} not found on Twitch")
    broadcaster_id = str(rows[0]["id"])
    _broadcaster_id_cache[channel_login.casefold()] = broadcaster_id
    return broadcaster_id


async def fetch_clips_for_window(
    http, headers, broadcaster_id: str, started_at: datetime, ended_at: datetime,
    *, client_id: str,
) -> list[dict]:
    if ended_at <= started_at:
        return []
    if ended_at - started_at > timedelta(days=6):
        clips_by_id: dict[str, dict] = {}
        cursor = started_at
        while cursor < ended_at:
            window_end = min(cursor + timedelta(days=6), ended_at)
            batch = await fetch_clips_for_window(
                http,
                headers,
                broadcaster_id,
                cursor,
                window_end,
                client_id=client_id,
            )
            for clip in batch:
                clip_id = str(clip.get("id") or "")
                if clip_id:
                    clips_by_id[clip_id] = clip
            cursor = window_end
        return list(clips_by_id.values())

    clips: list[dict] = []
    cursor: str | None = None

    while True:
        params: dict = {
            "broadcaster_id": broadcaster_id,
            "started_at": _to_iso(started_at),
            "ended_at": _to_iso(ended_at),
            "first": CLIPS_PAGE_SIZE,
        }
        if cursor:
            params["after"] = cursor

        data = await api_get(
            http, f"{TWITCH_API}/clips", headers, params, client_id=client_id,
        )
        batch = data.get("data") or []
        clips.extend(batch)

        pagination = data.get("pagination") or {}
        cursor = pagination.get("cursor")
        if not cursor or not batch:
            break

    if (
        len(clips) >= CLIP_RANGE_SPLIT_THRESHOLD
        and ended_at - started_at > timedelta(hours=1)
    ):
        midpoint = started_at + (ended_at - started_at) / 2
        left = await fetch_clips_for_window(
            http,
            headers,
            broadcaster_id,
            started_at,
            midpoint,
            client_id=client_id,
        )
        right = await fetch_clips_for_window(
            http,
            headers,
            broadcaster_id,
            midpoint,
            ended_at,
            client_id=client_id,
        )
        by_id = {str(clip.get("id")): clip for clip in (*left, *right)}
        return list(by_id.values())

    return clips


async def fetch_all_clips_by_streams(
    http, headers, broadcaster_id: str, streams: list[Stream],
    *, client_id: str,
) -> list[dict]:
    seen: set[str] = set()
    all_clips: list[dict] = []
    now = utc_now_naive()

    for idx, stream in enumerate(streams):
        started = stream.started_at
        if idx + 1 < len(streams):
            ended = streams[idx + 1].started_at
        else:
            ended = stream.ended_at or now

        window_clips = await fetch_clips_for_window(
            http, headers, broadcaster_id, started, ended, client_id=client_id,
        )

        new_count = 0
        for clip in window_clips:
            cid = clip["id"]
            if cid not in seen:
                seen.add(cid)
                all_clips.append(clip)
                new_count += 1

        log.info(
            "Stream %d/%d (%s): %d clips (%d new)",
            idx + 1,
            len(streams),
            started.strftime("%Y-%m-%d"),
            len(window_clips),
            new_count,
        )

    return all_clips


async def fetch_games(http, headers, twitch_game_ids: set[str], *, client_id: str) -> dict[str, str]:
    id_to_name: dict[str, str] = {}
    ids = [gid for gid in twitch_game_ids if gid and gid != "0"]

    for i in range(0, len(ids), GAMES_PAGE_SIZE):
        batch = ids[i : i + GAMES_PAGE_SIZE]
        params = [("id", gid) for gid in batch]
        data = await api_get(
            http, f"{TWITCH_API}/games", headers, params, client_id=client_id,
        )
        for row in data.get("data") or []:
            id_to_name[str(row["id"])] = row["name"]

    return id_to_name
