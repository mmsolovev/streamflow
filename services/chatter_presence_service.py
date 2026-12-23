"""Twitch chat presence polling and !видел lookup."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import aiohttp
import config.settings as settings
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from database.db import AsyncSessionLocal
from database.models import ChannelChatterPresence, UserProfile
from services.token_service import (
    get_current_tokens,
    try_refresh_token,
    validate_token,
)
from services.user_service import get_or_create_users_bulk
from utils.logger import get_logger

logger = get_logger("chatters.presence")
TWITCH_API = "https://api.twitch.tv/helix"
LOCAL_ZONE = ZoneInfo("Europe/Moscow")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _token() -> str | None:
    access_token, _ = get_current_tokens()
    return access_token or settings.TWITCH_ACCESS_TOKEN


async def _helix_get(path: str, params: dict[str, str | int]) -> dict:
    """GET Helix with one refresh attempt after an expired access token."""
    refreshed = False
    while True:
        access_token = _token()
        if not access_token:
            raise RuntimeError("TWITCH_TOKEN is not configured")
        headers = {
            "Client-ID": settings.CLIENT_ID or "",
            "Authorization": f"Bearer {access_token}",
        }
        async with aiohttp.ClientSession() as http:
            async with http.get(
                f"{TWITCH_API}{path}",
                headers=headers,
                params=params,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as response:
                if response.status == 401 and not refreshed:
                    refreshed_token = await try_refresh_token()
                    if refreshed_token:
                        refreshed = True
                        continue
                if response.status != 200:
                    body = await response.text()
                    raise RuntimeError(
                        f"Twitch Helix {path} returned HTTP {response.status}: {body[:300]}"
                    )
                return await response.json()


async def _resolve_channel_and_moderator() -> tuple[str, str, str]:
    access_token = _token()
    if not access_token:
        raise RuntimeError("TWITCH_TOKEN is not configured")

    token_info = await validate_token(access_token)
    if not token_info:
        refreshed_token = await try_refresh_token()
        if refreshed_token:
            access_token = refreshed_token
            token_info = await validate_token(access_token)
    if not token_info or not token_info.get("user_id"):
        raise RuntimeError("Twitch bot token could not be validated")

    moderator_id = str(token_info["user_id"])
    moderator_login = str(token_info.get("login") or "").casefold()
    expected_login = settings.TWITCH_CHATTERS_MODERATOR_LOGIN.casefold()
    if expected_login and moderator_login != expected_login:
        raise RuntimeError(
            "Twitch token belongs to @%s, expected @%s"
            % (moderator_login or "unknown", settings.TWITCH_CHATTERS_MODERATOR_LOGIN)
        )

    channel_login = settings.TWITCH_CHATTERS_CHANNEL.casefold()
    payload = await _helix_get("/users", {"login": channel_login})
    users = payload.get("data") or []
    if not users:
        raise RuntimeError(f"Twitch channel @{channel_login} was not found")
    return str(users[0]["id"]), channel_login, moderator_id


async def sync_chatters_once() -> dict[str, int | str]:
    """Poll all connected chatters and upsert their channel presence."""
    broadcaster_id, broadcaster_login, moderator_id = await _resolve_channel_and_moderator()
    rows: list[dict] = []
    cursor: str | None = None
    pages = 0

    while True:
        params: dict[str, str | int] = {
            "broadcaster_id": broadcaster_id,
            "moderator_id": moderator_id,
            "first": 1000,
        }
        if cursor:
            params["after"] = cursor
        payload = await _helix_get("/chat/chatters", params)
        rows.extend(payload.get("data") or [])
        pages += 1
        cursor = (payload.get("pagination") or {}).get("cursor")
        if not cursor:
            break

    now = _utcnow()
    identities = [
        (
            str(row.get("user_id") or ""),
            str(row.get("user_login") or "").strip(),
            str(row.get("user_name") or row.get("user_login") or "").strip(),
        )
        for row in rows
        if row.get("user_id") and row.get("user_login")
    ]

    async with AsyncSessionLocal() as session:
        users = await get_or_create_users_bulk(session, identities)
        presence_rows = []
        # Chatters can move between pages during a poll. PostgreSQL cannot
        # update the same conflict key twice within one INSERT.
        seen_user_ids = set()
        for twitch_user_id, login, _display_name in identities:
            user = users.get(twitch_user_id) or users.get(login)
            if user is None or user.id in seen_user_ids:
                continue
            seen_user_ids.add(user.id)
            presence_rows.append(
                {
                    "broadcaster_twitch_id": broadcaster_id,
                    "broadcaster_login": broadcaster_login,
                    "user_id": int(user.id),
                    "first_seen_at": now,
                    "last_seen_at": now,
                    "updated_at": now,
                }
            )

        if presence_rows:
            stmt = pg_insert(ChannelChatterPresence).values(presence_rows)
            stmt = stmt.on_conflict_do_update(
                constraint="uq_channel_chatter_presence_broadcaster_user",
                set_={
                    "broadcaster_login": stmt.excluded.broadcaster_login,
                    "last_seen_at": func.greatest(
                        ChannelChatterPresence.last_seen_at,
                        stmt.excluded.last_seen_at,
                    ),
                    "updated_at": stmt.excluded.updated_at,
                },
            )
            await session.execute(stmt)
        await session.commit()

    result = {
        "broadcaster": broadcaster_login,
        "chatters": len(presence_rows),
        "pages": pages,
    }
    logger.info(
        "Chatters sync completed: channel=%s chatters=%d pages=%d",
        broadcaster_login,
        len(presence_rows),
        pages,
    )
    return result


async def find_last_seen(login: str) -> datetime | None:
    normalized = login.strip().casefold()
    if not normalized:
        return None
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(ChannelChatterPresence.last_seen_at)
            .join(UserProfile, UserProfile.user_id == ChannelChatterPresence.user_id)
            .where(
                func.lower(ChannelChatterPresence.broadcaster_login)
                == settings.TWITCH_CHATTERS_CHANNEL.casefold(),
                func.lower(UserProfile.login) == normalized,
            )
            .order_by(ChannelChatterPresence.last_seen_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()


def format_last_seen(value: datetime) -> str:
    aware = value.replace(tzinfo=timezone.utc)
    return aware.astimezone(LOCAL_ZONE).strftime("%d.%m.%Y %H:%M")


class ChatterPresenceSyncWorker:
    """Poll connected users independently of stream/VOD synchronization."""

    def __init__(self, interval_seconds: int | None = None):
        self.interval_seconds = max(
            60,
            int(interval_seconds or settings.TWITCH_CHATTERS_SYNC_INTERVAL_SECONDS),
        )
        self._task: asyncio.Task | None = None
        self._stopping = False
        self._next_sync_at = 0.0

    async def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._stopping = False
        self._next_sync_at = 0.0
        self._task = asyncio.get_running_loop().create_task(
            self._run(), name="twitch-chatters-presence-sync"
        )
        logger.info("Chatters presence sync started (interval=%ss)", self.interval_seconds)

    async def stop(self) -> None:
        self._stopping = True
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    async def _run(self) -> None:
        while not self._stopping:
            try:
                now = time.monotonic()
                if now >= self._next_sync_at:
                    await sync_chatters_once()
                    self._next_sync_at = time.monotonic() + self.interval_seconds
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Chatters presence synchronization failed")
                self._next_sync_at = time.monotonic() + min(
                    self.interval_seconds, 300
                )
            await asyncio.sleep(min(60, self.interval_seconds))
