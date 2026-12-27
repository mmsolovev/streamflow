import asyncio
import os
import shutil
from pathlib import Path

import aiohttp
from services import twitch_http

import config.settings as settings
from services import bot_token_store as store
from config.settings import CLIENT_ID, CLIENT_SECRET
from utils.logger import get_logger

logger = get_logger("token_service")

_rotation = asyncio.Lock()

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
ENV_BACKUP_PATH = ENV_PATH.with_suffix(".env.bak")

CURRENT_ACCESS_TOKEN: str | None = None
CURRENT_REFRESH_TOKEN: str | None = None


def _load_env_tokens() -> tuple[str | None, str | None]:
    access_token = None
    refresh_token = None
    if not ENV_PATH.exists():
        return access_token, refresh_token
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("TWITCH_TOKEN="):
            raw = line.split("=", 1)[1]
            access_token = raw.removeprefix("oauth:")
        elif line.startswith("TWITCH_REFRESH_TOKEN="):
            refresh_token = line.split("=", 1)[1]
    return access_token, refresh_token


async def validate_token(access_token: str) -> dict | None:
    url = "https://id.twitch.tv/oauth2/validate"
    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        async with twitch_http.client() as session:
            async with session.get(url, headers=headers) as resp:
                if resp.status == 200:
                    return await resp.json()
                if resp.status == 401:
                    return None
                raise RuntimeError(f"Twitch validation unavailable (HTTP {resp.status})")
    except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
        raise RuntimeError("Twitch validation unavailable") from exc


async def refresh_access_token(refresh_token: str) -> dict | None:
    url = "https://id.twitch.tv/oauth2/token"
    params = {
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    }
    try:
        async with twitch_http.client() as session:
            async with session.post(url, data=params) as resp:
                if resp.status == 200:
                    return await resp.json()
                logger.warning("Refresh token request failed: %s", resp.status)
                return None
    except Exception as exc:
        logger.warning("Refresh token request error: %s", type(exc).__name__)
        return None


def update_env_tokens(access_token: str, refresh_token: str) -> None:
    path = store.store_path()
    if path:
        store.write_pair(path, access_token, refresh_token)
        return
    if not ENV_PATH.exists():
        raise RuntimeError("No writable token store configured")
    if not ENV_BACKUP_PATH.exists():
        shutil.copy2(ENV_PATH, ENV_BACKUP_PATH)

    lines = ENV_PATH.read_text(encoding="utf-8").splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    new_lines = []
    found_token = False
    found_refresh = False
    for line in lines:
        if line.startswith("TWITCH_TOKEN="):
            new_lines.append(f"TWITCH_TOKEN=oauth:{access_token}\n")
            found_token = True
        elif line.startswith("TWITCH_REFRESH_TOKEN="):
            new_lines.append(f"TWITCH_REFRESH_TOKEN={refresh_token}\n")
            found_refresh = True
        else:
            new_lines.append(line)
    if not found_token:
        new_lines.append(f"TWITCH_TOKEN=oauth:{access_token}\n")
    if not found_refresh:
        new_lines.append(f"TWITCH_REFRESH_TOKEN={refresh_token}\n")
    store.atomic_write(ENV_PATH, "".join(new_lines))


def get_current_tokens() -> tuple[str | None, str | None]:
    global CURRENT_ACCESS_TOKEN, CURRENT_REFRESH_TOKEN
    path = store.store_path()
    if CURRENT_ACCESS_TOKEN and not _read_only():
        return CURRENT_ACCESS_TOKEN, CURRENT_REFRESH_TOKEN
    pair = store.read_pair(path) if path else None
    if pair is None:
        token = os.getenv("TWITCH_TOKEN", "").removeprefix("oauth:")
        if token or path:
            pair = (token or None, os.getenv("TWITCH_REFRESH_TOKEN") or None)
        else:
            pair = _load_env_tokens()
    CURRENT_ACCESS_TOKEN, CURRENT_REFRESH_TOKEN = pair
    return pair


def _read_only() -> bool:
    return os.getenv("BOT_TOKEN_READ_ONLY") == "1"


def set_current_tokens(access_token: str, refresh_token: str | None) -> None:
    global CURRENT_ACCESS_TOKEN, CURRENT_REFRESH_TOKEN
    CURRENT_ACCESS_TOKEN = access_token
    CURRENT_REFRESH_TOKEN = refresh_token
    settings.TWITCH_ACCESS_TOKEN = access_token
    settings.TWITCH_TOKEN = os.environ["TWITCH_TOKEN"] = f"oauth:{access_token}"
    settings.TWITCH_REFRESH_TOKEN = refresh_token
    if refresh_token:
        os.environ["TWITCH_REFRESH_TOKEN"] = refresh_token


def _save(access: str, refresh: str) -> None:
    update_env_tokens(access, refresh)
    set_current_tokens(access, refresh)


async def save_twitchio_refresh(user_id: str, access: str, refresh: str) -> None:
    if str(user_id) != str(settings.BOT_ID) or _read_only():
        return
    async with _rotation:
        _save(access, refresh)


async def ensure_valid_token() -> str:
    access_token, refresh_token = get_current_tokens()
    if not access_token:
        raise RuntimeError("TWITCH_TOKEN is not set")
    if store.store_path() and not refresh_token:
        raise RuntimeError("TWITCH_REFRESH_TOKEN is not set")
    validation = await validate_token(access_token)
    if validation:
        if store.store_path() and str(validation.get("user_id")) != str(settings.BOT_ID):
            raise RuntimeError("Twitch token does not match BOT_ID")
        set_current_tokens(access_token, refresh_token)
        return access_token

    if not refresh_token:
        raise RuntimeError("Token is invalid and TWITCH_REFRESH_TOKEN is not set")
    access = await try_refresh_token(access_token)
    if not access:
        raise RuntimeError("Token refresh failed. Check Twitch availability and bot authorization")
    return access


async def try_refresh_token(rejected_access: str | None = None) -> str | None:
    """Coalesce simultaneous 401s, including late replies for the previous pair."""
    previous = rejected_access or get_current_tokens()[0]
    async with _rotation:
        current, refresh = get_current_tokens()
        if current and current != previous:
            return current
        if not refresh or _read_only():
            return None
        result = await refresh_access_token(refresh)
        if not result or not result.get("access_token"):
            return None
        access = result["access_token"]
        if store.store_path():
            info = await validate_token(access)
            if not info or str(info.get("user_id")) != str(settings.BOT_ID):
                raise RuntimeError("Refreshed Twitch token does not match BOT_ID")
        _save(access, result.get("refresh_token") or refresh)
        return access
