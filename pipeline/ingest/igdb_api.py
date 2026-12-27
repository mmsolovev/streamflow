from __future__ import annotations

"""
Ingest layer: fetch datasets from IGDB (upcoming games list, single-game metadata).
"""

import asyncio
import json
import random
from contextlib import asynccontextmanager
from itertools import batched
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from weakref import WeakKeyDictionary

import aiohttp

from services.shared_requests import shared_read
from services.igdb_service import build_igdb_auth_headers
from pipeline.transform.igdb_transform import (
    build_platforms_text,
    build_rating_text,
    extract_steam_url,
    normalize_cover_url,
    normalize_genres_text,
    parse_release_date,
    pick_best_match,
)
from utils.logger import get_logger


IGDB_GAMES_URL = "https://api.igdb.com/v4/games"

# IGDB docs: 4 req/sec and up to 8 open requests. We enforce both locally to avoid 429 spikes.
_IGDB_RATE_LIMIT_RPS = 1
_IGDB_MAX_INFLIGHT = 2

# Cache is intentionally short-ish: it protects IGDB from spam and speeds up repeated lookups.
_META_CACHE_TTL_SECONDS = 60 * 60  # 1 hour
_META_NEGATIVE_CACHE_TTL_SECONDS = 20  # "not found" cache


class _SlidingWindowRateLimiter:
    def __init__(self, *, max_calls: int, period_seconds: float):
        self._max_calls = max(1, int(max_calls))
        self._period = float(period_seconds)
        self._calls: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            async with self._lock:
                now = loop.time()
                while self._calls and (now - self._calls[0]) >= self._period:
                    self._calls.popleft()

                if len(self._calls) < self._max_calls:
                    self._calls.append(now)
                    return

                sleep_for = self._period - (now - self._calls[0])

            if sleep_for > 0:
                await asyncio.sleep(sleep_for)
            else:
                await asyncio.sleep(0)


@dataclass
class _IGDBCacheEntry:
    value: "RecommendationMetadata | None"
    expires_at: float  # loop.time()


@dataclass
class _IGDBLoopState:
    inflight: asyncio.Semaphore
    rate: _SlidingWindowRateLimiter
    meta_cache: dict[str, _IGDBCacheEntry]
    session: aiohttp.ClientSession | None = None
    search_cache: dict[tuple[str, int], tuple[float, list[RecommendationMetadata]]] = field(default_factory=dict)
    searches: int = 0
    owners: int = 0


_state_by_loop: "WeakKeyDictionary[asyncio.AbstractEventLoop, _IGDBLoopState]" = WeakKeyDictionary()


def _get_state() -> _IGDBLoopState:
    loop = asyncio.get_running_loop()
    state = _state_by_loop.get(loop)
    if state is not None:
        return state

    state = _IGDBLoopState(
        inflight=asyncio.Semaphore(_IGDB_MAX_INFLIGHT),
        rate=_SlidingWindowRateLimiter(max_calls=_IGDB_RATE_LIMIT_RPS, period_seconds=1.0),
        meta_cache={},
    )
    _state_by_loop[loop] = state
    return state


@dataclass
class RecommendationMetadata:
    title: str
    # Legacy field name; consumers persist the complete IGDB summary.
    description_short: str | None
    release_date: datetime | None
    release_precision: str
    steam_url: str | None
    rating_text: str | None
    platforms_text: str | None
    genres_text: str | None
    cover_url: str | None
    source_name: str
    source_game_id: str
    source_payload: str | None


def _metadata_from_payload(game: dict) -> RecommendationMetadata:
    release_date, release_precision = parse_release_date(game.get("first_release_date"))
    summary = game.get("summary")
    full_summary = summary.strip() if isinstance(summary, str) and summary.strip() else None
    return RecommendationMetadata(
        title=game.get("name") or "Unknown",
        # Keep the full IGDB summary: this value is persisted as description_en.
        description_short=full_summary,
        release_date=release_date,
        release_precision=release_precision,
        steam_url=extract_steam_url(game.get("websites")),
        rating_text=build_rating_text(game),
        platforms_text=build_platforms_text(game.get("platforms")),
        genres_text=normalize_genres_text(game.get("genres")),
        cover_url=normalize_cover_url(game.get("cover")),
        source_name="igdb",
        source_game_id=str(game.get("id")),
        source_payload=json.dumps(game, ensure_ascii=False),
    )


@asynccontextmanager
async def igdb_pool(*, requests_per_second: int):
    """One API, one bot and one ETL process split the IGDB account budget 2/1/1."""
    state = _get_state()
    if not state.owners:
        state.rate = _SlidingWindowRateLimiter(max_calls=requests_per_second, period_seconds=1)
        state.session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=30),
            connector=aiohttp.TCPConnector(limit=_IGDB_MAX_INFLIGHT, ttl_dns_cache=60),
            cookie_jar=aiohttp.DummyCookieJar(),
        )
    state.owners += 1
    try:
        yield
    finally:
        state.owners -= 1
        if not state.owners:
            _state_by_loop.pop(asyncio.get_running_loop(), None)
            await state.session.close()
            state.session = None


async def _request(state: _IGDBLoopState, body: str) -> list[dict] | None:
    async def fetch():
        if state.session is not None:
            return await _igdb_query(state, state.session, body)
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
            return await _igdb_query(state, session, body)

    # Bound time spent in the queue, authorization and all attempts together.
    try:
        async with asyncio.timeout(30):
            return await shared_read("igdb-query", body, fetch)
    except TimeoutError:
        return None


async def _igdb_query(state: _IGDBLoopState, session: aiohttp.ClientSession, body: str) -> list[dict] | None:
    """None means unavailable, an empty list means a successful lookup with no matches."""
    headers = await build_igdb_auth_headers()
    refreshed = False
    for attempt in range(1, 6):
        try:
            async with state.inflight:
                await state.rate.acquire()
                async with session.post(IGDB_GAMES_URL, data=body.encode("utf-8"), headers=headers) as resp:
                    status = resp.status
                    if status == 200:
                        data = await resp.json()
                        return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else None
                    await resp.read()
        except (asyncio.TimeoutError, aiohttp.ClientError, ValueError):
            status = 503

        # Neither the response nor an in-flight slot is held during OAuth or backoff.
        if attempt == 5:
            break
        if status == 401 and not refreshed:
            headers = await build_igdb_auth_headers(force_refresh=True, rejected=headers.get("Authorization"))
            refreshed = True
        elif status == 429 or status >= 500:
            await asyncio.sleep(min(5.0, 0.25 * (2**attempt)) + random.random() * 0.1)
        else:
            break
    return None


async def fetch_recommendation_metadata(search_query: str) -> RecommendationMetadata | None:
    state = _get_state()
    key = " ".join((search_query or "").casefold().split())
    if not key:
        return None
    cached = state.meta_cache.get(key)
    if cached and cached.expires_at > asyncio.get_running_loop().time():
        return cached.value

    async def fetch():
        body = f"""
        fields id,name,summary,first_release_date,total_rating,total_rating_count,aggregated_rating,aggregated_rating_count,
               genres.name,platforms.name,websites.url,cover.url;
        search "{search_query.replace('"', '')}";
        limit 10;
        """
        try:
            results = await _request(state, body)
            if results is None:
                return None
            best = pick_best_match(results, search_query) if results else None
            value = _metadata_from_payload(best) if best else None
        except Exception:
            get_logger("recommendations.metadata").exception("IGDB fetch failed")
            return None
        ttl = _META_CACHE_TTL_SECONDS if value else _META_NEGATIVE_CACHE_TTL_SECONDS
        if len(state.meta_cache) >= 512 and key not in state.meta_cache:
            state.meta_cache.pop(next(iter(state.meta_cache)))
        state.meta_cache[key] = _IGDBCacheEntry(value, asyncio.get_running_loop().time() + ttl)
        return value

    return await shared_read("igdb-name", key, fetch)


class IGDBSearchBusy(Exception):
    """The suggestions endpoint already has enough distinct outstanding searches."""


class IGDBSearchUnavailable(Exception):
    """A provider failure must not look like a successful empty search."""


async def search_recommendation_candidates(
    search_query: str, limit: int = 8,
) -> list[RecommendationMetadata]:
    """Return suggestions in IGDB relevance order without queueing unlimited searches."""
    state = _get_state()
    query = " ".join((search_query or "").replace('"', "").split())
    if not query or limit <= 0:
        return []
    key = (query.casefold(), int(limit))
    loop = asyncio.get_running_loop()
    cached = state.search_cache.get(key)
    if cached and cached[0] > loop.time():
        return cached[1].copy()

    async def fetch():
        if state.searches >= 4:
            raise IGDBSearchBusy
        state.searches += 1
        try:
            body = f"""
            fields id,name,summary,first_release_date,total_rating,total_rating_count,aggregated_rating,aggregated_rating_count,
                   genres.name,platforms.name,websites.url,cover.url;
            search "{query}";
            limit {int(limit)};
            """
            results = await _request(state, body)
            if results is None:
                raise IGDBSearchUnavailable
            items = [_metadata_from_payload(item) for item in results]
            if len(state.search_cache) >= 64 and key not in state.search_cache:
                state.search_cache.pop(next(iter(state.search_cache)))
            state.search_cache[key] = (loop.time() + (30 if items else 10), items)
            return items
        except IGDBSearchUnavailable:
            raise
        except Exception as exc:
            get_logger("recommendations.search").exception("IGDB search failed")
            raise IGDBSearchUnavailable from exc
        finally:
            state.searches -= 1

    return (await shared_read("igdb-suggestions", key, fetch)).copy()


async def fetch_top_upcoming_games(limit: int = 15, *, strict: bool = False) -> list[RecommendationMetadata]:
    if limit <= 0:
        return []

    state = _get_state()
    now_dt = datetime.now(timezone.utc)
    now = int(now_dt.timestamp())
    month_later = int((now_dt + timedelta(days=30)).timestamp())
    body = f"""
    fields
        id,name,summary,
        first_release_date,
        hypes,follows,
        genres.name,platforms.name,
        websites.url,cover.url;
    where
        first_release_date != null &
        first_release_date >= {now} &
        first_release_date <= {month_later} &
        platforms.name = ("PC (Microsoft Windows)", "PlayStation 5", "PlayStation 4");
    sort hypes desc;
    limit 50;
    """

    results = await _request(state, body)
    if results is None and strict:
        raise IGDBSearchUnavailable("IGDB upcoming releases unavailable")
    if not results:
        return []

    output: list[RecommendationMetadata] = []

    for game in results:
        try:
            release_ts = int(game.get("first_release_date"))
        except (TypeError, ValueError):
            continue
        if release_ts < now or release_ts > month_later:
            continue

        if not build_platforms_text(game.get("platforms")):
            continue

        output.append(_metadata_from_payload(game))

        if len(output) >= limit:
            break

    return output


async def fetch_games_by_ids(game_ids: list[str], *, strict: bool = False) -> list[dict]:
    """
    Fetches game data from IGDB for a given list of game IDs.
    """
    if not game_ids:
        return []

    state = _get_state()
    ids = dict.fromkeys(str(value) for value in game_ids if str(value).isascii() and str(value).isdigit())
    output = []
    for batch in batched(ids, 500):
        body = f"""
            fields id, name, first_release_date;
            where id = ({",".join(batch)});
            limit 500;
        """
        rows = await _request(state, body)
        if rows is None:
            if strict:
                raise IGDBSearchUnavailable("IGDB release dates unavailable")
            return []
        output.extend(rows)
    return output


async def fetch_igdb_metadata(game_name: str) -> RecommendationMetadata | None:
    return await fetch_recommendation_metadata(game_name)


async def fetch_igdb_metadata_by_id(igdb_id: str | int) -> RecommendationMetadata | None:
    """Fetch full IGDB metadata for a specific IGDB game id (no name search)."""
    try:
        numeric_id = int(igdb_id)
    except (TypeError, ValueError):
        return None

    state = _get_state()

    body = f"""
    fields id,name,summary,first_release_date,total_rating,total_rating_count,aggregated_rating,aggregated_rating_count,
           genres.name,platforms.name,websites.url,cover.url;
    where id = {numeric_id};
    limit 1;
    """
    results = await _request(state, body)

    if not results:
        return None
    return _metadata_from_payload(results[0])


async def fetch_igdb_metadata_by_slug(igdb_slug: str) -> RecommendationMetadata | None:
    """Fetch full metadata for an exact IGDB website slug."""
    import re

    slug = str(igdb_slug or "").strip().casefold()
    if not slug or not re.fullmatch(r"[a-z0-9-]+", slug):
        return None

    state = _get_state()
    body = f"""
    fields id,name,summary,first_release_date,total_rating,total_rating_count,aggregated_rating,aggregated_rating_count,
           genres.name,platforms.name,websites.url,cover.url;
    where slug = "{slug}";
    limit 1;
    """
    results = await _request(state, body)

    if not results:
        return None
    return _metadata_from_payload(results[0])


async def ingest_top_upcoming_games(limit: int = 15, *, strict: bool = False) -> list[RecommendationMetadata]:
    return await fetch_top_upcoming_games(limit=int(limit), strict=strict)


async def ingest_recommendation_metadata(game_name: str) -> RecommendationMetadata | None:
    return await fetch_recommendation_metadata(game_name)


__all__ = [
    "RecommendationMetadata",
    "fetch_games_by_ids",
    "fetch_igdb_metadata",
    "fetch_igdb_metadata_by_id",
    "fetch_igdb_metadata_by_slug",
    "fetch_recommendation_metadata",
    "fetch_top_upcoming_games",
    "ingest_recommendation_metadata",
    "ingest_top_upcoming_games",
    "search_recommendation_candidates",
]
