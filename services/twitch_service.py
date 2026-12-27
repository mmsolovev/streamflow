import logging
import time

import aiohttp

from config.settings import TWITCH_PRIMARY_CHANNEL, CLIENT_ID, CLIENT_SECRET
from services import twitch_http

TOKEN_URL = "https://id.twitch.tv/oauth2/token"
GAMES_URL = "https://api.twitch.tv/helix/games"
STREAMS_URL = "https://api.twitch.tv/helix/streams"
USERS_URL = "https://api.twitch.tv/helix/users"

logger = logging.getLogger(__name__)

_app_token_cache: dict = {"token": None, "expires_at": 0.0}
_game_cache: dict[str, tuple[float, dict | None]] = {}
_display_name_cache: dict[str, tuple[float, str | None]] = {}


async def get_user_display_name(login: str) -> str | None:
    """Return the public Twitch display name for a login, when available."""
    if not CLIENT_ID or not CLIENT_SECRET:
        return None

    cached = _display_name_cache.get(login)
    if cached and cached[0] > time.monotonic():
        return cached[1]

    try:
        return await twitch_http.shared_read(
            "user-display-name", login, lambda: _fetch_user_display_name(login)
        )
    except (aiohttp.ClientError, TimeoutError, RuntimeError, ValueError) as exc:
        logger.warning("Twitch display name lookup failed for %s: %s", login, exc)
        return None


async def _fetch_user_display_name(login: str) -> str | None:
    token = await get_app_access_token()
    headers = {"Client-ID": CLIENT_ID, "Authorization": f"Bearer {token}"}
    async with twitch_http.client() as session:
        async with session.get(USERS_URL, headers=headers, params={"login": login}) as resp:
            if resp.status == 401:
                invalidate_app_token(token)
            if resp.status != 200:
                raise RuntimeError(f"Twitch Helix /users returned HTTP {resp.status}")
            payload = await resp.json()

    rows = payload.get("data") or []
    display_name = rows[0].get("display_name") if rows else None
    if len(_display_name_cache) >= 1024:
        _display_name_cache.pop(next(iter(_display_name_cache)))
    ttl = 6 * 60 * 60 if display_name else 300
    _display_name_cache[login] = (time.monotonic() + ttl, display_name)
    return display_name


async def get_current_game():
    return await twitch_http.shared_read("stream", TWITCH_PRIMARY_CHANNEL, _fetch_current_game)


async def _fetch_current_game():
    url = f"{STREAMS_URL}?user_login={TWITCH_PRIMARY_CHANNEL}"
    token = await get_app_access_token()
    headers = {
        "Client-ID": CLIENT_ID,
        "Authorization": f"Bearer {token}",
    }

    async with twitch_http.client() as session:
        async with session.get(url, headers=headers) as resp:
            if resp.status == 401:
                invalidate_app_token(token)
                return None
            data = await resp.json()
            if data.get("data"):
                return data["data"][0].get("game_name")
    return None


async def get_game_by_category_id(category_id: str | int) -> dict | None:
    """Fetch a Twitch category and its IGDB ID through Helix Get Games.

    Twitch's ``igdb_id`` is empty when Twitch has no known IGDB mapping.
    Positive responses are cached for six hours; misses are cached briefly.
    """
    category_id = str(category_id or "").strip()
    if not category_id:
        return None

    now = time.monotonic()
    cached = _game_cache.get(category_id)
    if cached and cached[0] > now:
        return cached[1]

    return await twitch_http.shared_read("category", category_id, lambda: _fetch_category(category_id))


async def _fetch_category(category_id: str) -> dict | None:
    token = await get_app_access_token()
    headers = {
        "Client-ID": CLIENT_ID,
        "Authorization": f"Bearer {token}",
    }
    async with twitch_http.client() as session:
        async with session.get(
            GAMES_URL,
            headers=headers,
            params={"id": category_id},
        ) as resp:
            if resp.status == 401:
                invalidate_app_token(token)
            if resp.status != 200:
                body = await resp.text()
                raise RuntimeError(
                    f"Twitch Helix /games returned HTTP {resp.status}: {body[:300]}"
                )
            payload = await resp.json()

    if len(_game_cache) >= 1024:
        _game_cache.pop(next(iter(_game_cache)))
    now = time.monotonic()
    rows = payload.get("data") or []
    if not rows:
        _game_cache[category_id] = (now + 300, None)
        return None

    row = rows[0]
    result = {
        "id": str(row.get("id") or category_id),
        "name": str(row.get("name") or "").strip() or None,
        "igdb_id": str(row.get("igdb_id") or "").strip() or None,
        "box_art_url": str(row.get("box_art_url") or "").strip() or None,
    }
    _game_cache[category_id] = (now + 6 * 60 * 60, result)
    return result


def invalidate_app_token(rejected: str) -> None:
    """A delayed 401 must not evict a more recently issued token."""
    if _app_token_cache.get("token") == rejected:
        _app_token_cache.clear()


async def get_app_access_token() -> str:
    cached = _app_token_cache.get("token")
    if cached and _app_token_cache.get("expires_at", 0.0) > time.monotonic() + 60:
        return cached
    return await twitch_http.shared_read("app-token", CLIENT_ID, _fetch_app_token)


async def _fetch_app_token() -> str:
    params = {
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "grant_type": "client_credentials",
    }
    async with twitch_http.client() as session:
        async with session.post(TOKEN_URL, data=params, allow_redirects=False) as resp:
            if resp.status != 200:
                raise RuntimeError(f"Twitch application token unavailable (HTTP {resp.status})")
            data = await resp.json()

    token = data.get("access_token")
    if not isinstance(token, str) or not token.strip():
        raise RuntimeError("Twitch returned no application token")
    # Do not assume a lifetime for tokens without expiry information.
    expires = int(data.get("expires_in") or 0)
    _app_token_cache.update(token=token, expires_at=time.monotonic() + expires)
    return token
