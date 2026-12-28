"""Read-only access to Steam profile, wishlist and public store data."""

from dataclasses import dataclass
from datetime import UTC, datetime
import json

import aiohttp


_API = "https://api.steampowered.com"
_STORE = "https://store.steampowered.com"


class SteamServiceError(RuntimeError):
    """Steam could not return usable data."""

    def __init__(self, message: str, *, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class SteamGame:
    game_id: str
    name: str


@dataclass(frozen=True)
class SteamStoreGame:
    name: str
    release_label: str | None
    coming_soon: bool


@dataclass(frozen=True)
class SteamReviews:
    positive: int
    total: int

    @property
    def score(self) -> float | None:
        return 100 * self.positive / self.total if self.total else None


async def _read(session, url, params, *, api_key=None):
    try:
        async with session.get(
            url, params=params, allow_redirects=False,
            headers={"x-webapi-key": api_key} if api_key else None,
            timeout=aiohttp.ClientTimeout(total=10),
        ) as response:
            if response.status != 200:
                raise SteamServiceError(f"Steam returned HTTP {response.status}", status=response.status)
            payload = await response.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
        raise SteamServiceError(f"Steam request failed ({type(exc).__name__})") from None
    if not isinstance(payload, dict):
        raise SteamServiceError("Unexpected Steam response")
    return payload


async def get_current_game(session: aiohttp.ClientSession, steam_id: str, api_key: str) -> SteamGame | None:
    """Return Steam's visible game status for a single configured profile."""
    if not api_key:
        raise SteamServiceError("STEAM_WEB_API_KEY is not configured")
    payload = await _read(
        session, f"{_API}/ISteamUser/GetPlayerSummaries/v2/",
        {"steamids": steam_id}, api_key=api_key,
    )
    try:
        player = next(player for player in payload["response"]["players"] if player["steamid"] == steam_id)
    except (KeyError, TypeError, StopIteration):
        raise SteamServiceError("Steam profile unavailable") from None
    game_id, name = player.get("gameid"), player.get("gameextrainfo")
    return SteamGame(str(game_id), name) if game_id and isinstance(name, str) and name else None


async def get_wishlist(session: aiohttp.ClientSession, steam_id: str) -> tuple[int, ...]:
    payload = await _read(session, f"{_API}/IWishlistService/GetWishlist/v1/", {"steamid": steam_id})
    try:
        items = payload["response"]["items"]
        if not isinstance(items, list):
            raise TypeError
        app_ids = tuple(dict.fromkeys(item["appid"] for item in items))
        if any(type(app_id) is not int or app_id <= 0 for app_id in app_ids):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise SteamServiceError("Steam wishlist unavailable or private") from None
    return app_ids


async def get_store_game(session: aiohttp.ClientSession, app_id: int) -> SteamStoreGame | None:
    payload = await _read(session, f"{_STORE}/api/appdetails", {"appids": app_id, "l": "english"})
    try:
        result = payload[str(app_id)]
        if result["success"] is False:
            return None
        game = result["data"]
        name = game["name"]
        release = game["release_date"]
        coming_soon = release["coming_soon"]
        label = release["date"]
        if not isinstance(name, str) or not isinstance(label, str) or type(coming_soon) is not bool:
            raise TypeError
    except (KeyError, TypeError):
        raise SteamServiceError("Unexpected Steam store response") from None
    return SteamStoreGame(name.strip(), label.strip() or None, coming_soon)


async def get_release_times(
    session: aiohttp.ClientSession, app_ids: tuple[int, ...],
) -> dict[int, datetime | None]:
    """Read exact Steam timestamps. Missing items are distinct from date-only items."""
    if not app_ids:
        return {}
    payload = await _read(session, f"{_API}/IStoreBrowseService/GetItems/v1/", {
        "input_json": json.dumps({
            "ids": [{"appid": app_id} for app_id in app_ids],
            "context": {"language": "english", "country_code": "US"},
            "data_request": {"include_release": True},
        }),
    })
    response = payload.get("response")
    if not isinstance(response, dict) or not isinstance(response.get("store_items"), list):
        raise SteamServiceError("Unexpected Steam release response")

    releases = {}
    for item in response["store_items"]:
        if not isinstance(item, dict) or item.get("success") != 1:
            continue
        app_id = item.get("appid")
        release = item.get("release", {})
        if type(app_id) is not int or not isinstance(release, dict):
            continue
        stamp = release.get("steam_release_date")
        full_date = release.get("coming_soon_display") in (None, "", "date_full")
        releases[app_id] = (
            datetime.fromtimestamp(stamp, UTC)
            if full_date and not release.get("is_abridged_release_date")
            and type(stamp) is int and 0 < stamp < 2**32 - 1
            else None
        )
    return releases


async def get_reviews(session: aiohttp.ClientSession, app_id: int) -> SteamReviews:
    payload = await _read(session, f"{_API}/IUserReviewsService/GetAppReviews/v1/", {
        "input_json": json.dumps({"appid": app_id, "languages": ["all"], "num_per_page": 1}),
    })
    try:
        summary = payload["response"]["query_summary"]
        positive, total = summary["total_positive"], summary["total_reviews"]
        if type(positive) is not int or type(total) is not int or not 0 <= positive <= total:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise SteamServiceError("Unexpected Steam reviews response") from None
    return SteamReviews(positive, total)
