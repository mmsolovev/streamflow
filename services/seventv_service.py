"""7TV emote pool driven by a Twitch Channel Points reward.

The 7TV credential is intentionally independent from Twitch's streamer OAuth
credential.  Twitch is used only to read/fulfil the reward; mutations of the
7TV emote set use ``SEVENTV_TOKEN``.
"""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

import aiohttp
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

import config.settings as app_settings
from backend.security.twitch_tokens import get_streamer_access_token
from database.db import AsyncSessionLocal
from database.models import (
    SevenTvPoolEntry,
    SevenTvRedemption,
    SevenTvSettings,
    TwitchReward,
    User,
    UserProfile,
)
from services.streamer_service import resolve_primary_streamer_id
from services.vip_steal_service import TwitchVipApi, TwitchVipError
from utils.logger import get_logger


REWARD_TITLE = "Добавить смайлик 7TV"
REWARD_PROMPT = "Вставьте ссылку на смайлик 7TV"
SEVENTV_GQL_URL = "https://api.7tv.app/v4/gql"
_EMOTE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{20,40}$")
_ALIAS_RE = re.compile(r"[^A-Za-z0-9_]+")


class SevenTvError(RuntimeError):
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _parse_twitch_time(value: str | None) -> datetime:
    if not value:
        return _utcnow()
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return _utcnow()
    return parsed.astimezone(timezone.utc).replace(tzinfo=None) if parsed.tzinfo else parsed


def extract_emote_id(value: str | None) -> str | None:
    """Extract a 7TV emote id only from a 7TV emote URL."""
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        parsed = urlparse(raw)
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in {
        "7tv.app",
        "www.7tv.app",
        "7tv.io",
        "www.7tv.io",
    }:
        return None
    parts = [part for part in parsed.path.split("/") if part]
    for marker in ("emotes", "emote"):
        if marker in parts:
            index = parts.index(marker)
            if index + 1 < len(parts) and _EMOTE_ID_RE.fullmatch(parts[index + 1]):
                return parts[index + 1]
    return None


def _alias(value: str | None, emote_id: str) -> str:
    normalized = _ALIAS_RE.sub("", (value or "")).strip("_")
    return (normalized[:100] or f"emote_{emote_id[:8]}")


class SevenTvApi:
    def __init__(self, token: str):
        self.token = token

    async def _request(self, query: str, variables: dict) -> dict:
        timeout = aiohttp.ClientTimeout(total=20)
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "User-Agent": "streamflow/7tv-emote-rewards",
        }
        async with aiohttp.ClientSession(timeout=timeout) as client:
            async with client.post(
                SEVENTV_GQL_URL,
                headers=headers,
                json={"query": query, "variables": variables},
            ) as response:
                body = await response.json(content_type=None)
                if response.status >= 400:
                    raise SevenTvError(f"7TV GraphQL returned HTTP {response.status}: {str(body)[:300]}")
                errors = body.get("errors") or []
                if errors:
                    raise SevenTvError(str(errors[0].get("message") or errors[0])[:500])
                return body.get("data") or {}

    async def get_emote(self, emote_id: str) -> dict:
        data = await self._request(
            """
            query Emote($id: Id!) {
              emotes { emote(id: $id) { id defaultName deleted } }
            }
            """,
            {"id": emote_id},
        )
        emote = (data.get("emotes") or {}).get("emote")
        if not emote or emote.get("deleted"):
            raise SevenTvError("Смайлик 7TV не найден или удалён")
        return emote

    async def get_set(self, set_id: str) -> dict:
        data = await self._request(
            """
            query EmoteSet($id: Id!) {
              emoteSets {
                emoteSet(id: $id) {
                  id capacity
                  emotes(page: 1, perPage: 1000) {
                    items { id alias emote { id defaultName } }
                  }
                }
              }
            }
            """,
            {"id": set_id},
        )
        result = (data.get("emoteSets") or {}).get("emoteSet")
        if not result:
            raise SevenTvError("Набор смайликов 7TV не найден")
        return result

    async def add_emote(self, set_id: str, emote_id: str, alias: str) -> None:
        await self._request(
            """
            mutation AddEmote($setId: Id!, $emote: EmoteSetEmoteId!) {
              emoteSets { emoteSet(id: $setId) {
                addEmote(id: $emote) { id }
              } }
            }
            """,
            {"setId": set_id, "emote": {"emoteId": emote_id, "alias": alias}},
        )

    async def remove_emote(self, set_id: str, emote_id: str, alias: str) -> None:
        await self._request(
            """
            mutation RemoveEmote($setId: Id!, $emote: EmoteSetEmoteId!) {
              emoteSets { emoteSet(id: $setId) {
                removeEmote(id: $emote) { id }
              } }
            }
            """,
            {"setId": set_id, "emote": {"emoteId": emote_id, "alias": alias}},
        )


def _defaults() -> dict:
    return {
        "pool_size": app_settings.SEVENTV_POOL_SIZE,
        "reward_cost": app_settings.SEVENTV_REWARD_COST,
    }


async def get_or_create_settings(session: AsyncSession, streamer_id: int) -> SevenTvSettings:
    row = (
        await session.execute(select(SevenTvSettings).where(SevenTvSettings.streamer_id == streamer_id))
    ).scalar_one_or_none()
    if row is None:
        now = _utcnow()
        row = SevenTvSettings(streamer_id=streamer_id, created_at=now, updated_at=now, **_defaults())
        session.add(row)
        await session.flush()
    return row


async def _context(session: AsyncSession) -> tuple[int, str, str]:
    streamer_id = await resolve_primary_streamer_id(session)
    streamer = await session.get(User, streamer_id)
    if streamer is None or not streamer.twitch_user_id:
        raise TwitchVipError("Основной стример не найден в Twitch")
    token = await get_streamer_access_token(session, streamer_id)
    return streamer_id, str(streamer.twitch_user_id), token


async def _ensure_user(session: AsyncSession, twitch_id: str, login: str, display_name: str) -> User | None:
    if not twitch_id:
        return None
    user = (await session.execute(select(User).where(User.twitch_user_id == twitch_id))).scalar_one_or_none()
    now = _utcnow()
    if user is None:
        user = User(twitch_user_id=twitch_id, created_at=now)
        session.add(user)
        await session.flush()
    profile = (
        await session.execute(
            select(UserProfile).where(UserProfile.user_id == user.id, UserProfile.is_current.is_(True))
        )
    ).scalar_one_or_none()
    if profile is None:
        profile = UserProfile(user_id=user.id, is_current=True, first_seen_at=now)
        session.add(profile)
    profile.login = login or profile.login
    profile.display_name = display_name or profile.display_name or login
    profile.last_seen_at = now
    profile.updated_at = now
    return user


async def _sync_reward(
    session: AsyncSession,
    settings: SevenTvSettings,
    api: TwitchVipApi,
    broadcaster_id: str,
) -> TwitchReward:
    remote_rewards = await api.list_rewards(broadcaster_id)
    remote = next((item for item in remote_rewards if str(item.get("id")) == str(settings.twitch_reward_id)), None)
    if remote is None:
        remote = next((item for item in remote_rewards if item.get("title") == REWARD_TITLE), None)
    if remote is None:
        remote = await api.create_reward(
            broadcaster_id,
            REWARD_TITLE,
            int(settings.reward_cost),
            prompt=REWARD_PROMPT,
            user_input_required=True,
        )
    if not remote or not remote.get("id"):
        raise TwitchVipError("Не удалось создать награду 7TV в Twitch")
    if (
        int(remote.get("cost") or 0) != int(settings.reward_cost)
        or bool(remote.get("is_paused"))
        or not bool(remote.get("is_user_input_required"))
    ):
        remote = await api.update_reward(
            broadcaster_id,
            str(remote["id"]),
            cost=int(settings.reward_cost),
            paused=False,
            prompt=REWARD_PROMPT,
            user_input_required=True,
        )
    row = (
        await session.execute(
            select(TwitchReward).where(
                TwitchReward.streamer_id == settings.streamer_id,
                TwitchReward.title == REWARD_TITLE,
            )
        )
    ).scalar_one_or_none()
    now = _utcnow()
    if row is None:
        row = TwitchReward(
            streamer_id=settings.streamer_id,
            twitch_reward_id=str(remote["id"]),
            title=REWARD_TITLE,
            prompt=REWARD_PROMPT,
            cost=int(settings.reward_cost),
            is_enabled=True,
            is_paused=False,
            background_color="#00AEEF",
            synced_at=now,
            created_at=now,
        )
        session.add(row)
    else:
        row.twitch_reward_id = str(remote["id"])
        row.cost = int(settings.reward_cost)
        row.is_enabled = True
        row.is_paused = False
        row.synced_at = now
    settings.twitch_reward_id = str(remote["id"])
    await session.flush()
    return row


async def _ingest(
    session: AsyncSession,
    settings: SevenTvSettings,
    reward: TwitchReward,
    api: TwitchVipApi,
    broadcaster_id: str,
) -> int:
    inserted = 0
    for remote in await api.list_unfulfilled(broadcaster_id, reward.twitch_reward_id):
        twitch_id = str(remote.get("id") or "").strip()
        if not twitch_id:
            continue
        exists = (
            await session.execute(
                select(SevenTvRedemption).where(SevenTvRedemption.twitch_redemption_id == twitch_id)
            )
        ).scalar_one_or_none()
        if exists is not None:
            continue
        user_data = remote.get("user") or {}
        user = await _ensure_user(
            session,
            str(user_data.get("id") or "").strip(),
            str(user_data.get("login") or "").strip().casefold(),
            str(user_data.get("display_name") or user_data.get("login") or "").strip(),
        )
        redemption = SevenTvRedemption(
            settings_id=settings.id,
            twitch_redemption_id=twitch_id,
            user_id=user.id if user else None,
            user_input=remote.get("user_input") or None,
            status="queued",
            redeemed_at=_parse_twitch_time(remote.get("redeemed_at")),
        )
        session.add(redemption)
        await session.flush()
        inserted += 1
    await session.commit()
    return inserted


async def _claim(session: AsyncSession, settings_id: int) -> SevenTvRedemption | None:
    row = (
        await session.execute(
            select(SevenTvRedemption)
            .where(
                SevenTvRedemption.settings_id == settings_id,
                SevenTvRedemption.status.in_(["queued", "awaiting_fulfillment"]),
            )
            .order_by(SevenTvRedemption.redeemed_at, SevenTvRedemption.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    row.status = "processing"
    row.processing_started_at = _utcnow()
    await session.commit()
    return row


async def _update_redemption(
    session: AsyncSession,
    api: TwitchVipApi,
    broadcaster_id: str,
    reward_id: str,
    redemption: SevenTvRedemption,
    status: str,
) -> None:
    await api.update_redemption(broadcaster_id, reward_id, redemption.twitch_redemption_id, status)
    redemption.status = "completed" if status == "FULFILLED" else "refunded"
    redemption.processed_at = _utcnow()


async def _process(
    session: AsyncSession,
    settings: SevenTvSettings,
    redemption: SevenTvRedemption,
    reward: TwitchReward,
    twitch_api: TwitchVipApi,
    seventv_api: SevenTvApi,
    broadcaster_id: str,
) -> None:
    if redemption.status == "processing" and redemption.emote_id:
        try:
            await _update_redemption(session, twitch_api, broadcaster_id, reward.twitch_reward_id, redemption, "FULFILLED")
            await session.commit()
        except Exception as exc:
            redemption.status = "awaiting_fulfillment"
            redemption.error_message = str(exc)[:1000]
            await session.commit()
        return

    emote_id = extract_emote_id(redemption.user_input)
    if not emote_id or not settings.emote_set_id:
        try:
            await _update_redemption(session, twitch_api, broadcaster_id, reward.twitch_reward_id, redemption, "CANCELED")
        except Exception as exc:
            redemption.status = "queued"
            redemption.error_message = str(exc)[:1000]
            await session.commit()
            return
        redemption.error_message = "Нужна ссылка вида https://7tv.app/emotes/<id>" if not emote_id else "Не настроен набор 7TV"
        await session.commit()
        return

    emote = await seventv_api.get_emote(emote_id)
    alias = _alias(emote.get("defaultName"), emote_id)
    current_set = await seventv_api.get_set(settings.emote_set_id)
    remote_items = current_set.get("emotes", {}).get("items", [])
    if any(str(item.get("emote", {}).get("id")) == emote_id for item in remote_items):
        await _update_redemption(session, twitch_api, broadcaster_id, reward.twitch_reward_id, redemption, "CANCELED")
        redemption.error_message = "Этот смайлик уже есть в наборе 7TV"
        await session.commit()
        return

    active = (
        await session.execute(
            select(SevenTvPoolEntry)
            .where(SevenTvPoolEntry.settings_id == settings.id, SevenTvPoolEntry.removed_at.is_(None))
            .order_by(SevenTvPoolEntry.added_at, SevenTvPoolEntry.id)
        )
    ).scalars().all()
    active_ids = {entry.emote_id for entry in active}
    if emote_id in active_ids:
        await _update_redemption(session, twitch_api, broadcaster_id, reward.twitch_reward_id, redemption, "CANCELED")
        redemption.error_message = "Этот смайлик уже добавлялся этой наградой"
        await session.commit()
        return

    evicted = active[0] if len(active) >= settings.pool_size else None
    if evicted is not None:
        await seventv_api.remove_emote(settings.emote_set_id, evicted.emote_id, evicted.alias)
    try:
        await seventv_api.add_emote(settings.emote_set_id, emote_id, alias)
    except Exception:
        if evicted is not None:
            try:
                await seventv_api.add_emote(settings.emote_set_id, evicted.emote_id, evicted.alias)
            except Exception as restore_exc:
                redemption.error_message = f"Не удалось добавить смайлик и восстановить старый: {restore_exc}"[:1000]
                redemption.status = "queued"
                await session.commit()
                return
        await _update_redemption(session, twitch_api, broadcaster_id, reward.twitch_reward_id, redemption, "CANCELED")
        redemption.error_message = "7TV не принял смайлик"
        await session.commit()
        return

    now = _utcnow()
    entry = SevenTvPoolEntry(
        settings_id=settings.id,
        emote_id=emote_id,
        alias=alias,
        source_redemption_id=redemption.id,
        added_at=now,
    )
    session.add(entry)
    await session.flush()
    if evicted is not None:
        evicted.removed_at = now
    redemption.emote_id = emote_id
    redemption.alias = alias
    try:
        await _update_redemption(session, twitch_api, broadcaster_id, reward.twitch_reward_id, redemption, "FULFILLED")
    except Exception as exc:
        redemption.status = "awaiting_fulfillment"
        redemption.error_message = str(exc)[:1000]
    await session.commit()


async def _tick(logger) -> None:
    async with AsyncSessionLocal() as session:
        try:
            streamer_id = await resolve_primary_streamer_id(session)
            settings = await get_or_create_settings(session, streamer_id)
            await session.commit()
            if not settings.enabled:
                return
            if not app_settings.SEVENTV_TOKEN:
                raise SevenTvError("SEVENTV_TOKEN не настроен")
            _, broadcaster_id, twitch_token = await _context(session)
            twitch_api = TwitchVipApi(twitch_token)
            seventv_api = SevenTvApi(app_settings.SEVENTV_TOKEN)
            async with AsyncSessionLocal() as work_session:
                settings = await work_session.get(SevenTvSettings, settings.id)
                reward = await _sync_reward(work_session, settings, twitch_api, broadcaster_id)
                inserted = await _ingest(work_session, settings, reward, twitch_api, broadcaster_id)
                redemption = await _claim(work_session, settings.id)
                if redemption is not None:
                    # A rollback expires ORM attributes, including the primary key.
                    redemption_id = redemption.id
                    try:
                        await _process(work_session, settings, redemption, reward, twitch_api, seventv_api, broadcaster_id)
                    except Exception as exc:
                        await work_session.rollback()
                        retry = await work_session.get(SevenTvRedemption, redemption_id)
                        if retry is not None:
                            retry.status = "queued"
                            retry.error_message = str(exc)[:1000]
                            await work_session.commit()
                        logger.warning("[7TV] redemption %s returned to queue: %s", redemption_id, exc)
                if inserted:
                    logger.info("[7TV] queued %s new Channel Points redemption(s)", inserted)
        except Exception:
            logger.exception("[7TV] synchronization tick failed")


class SevenTvWorker:
    def __init__(self):
        self.logger = get_logger("seventv")
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._task = asyncio.create_task(self._run(), name="seventv-worker")
        self.logger.info("[7TV] worker started (interval=%ss)", app_settings.SEVENTV_SYNC_INTERVAL_SECONDS)

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        await asyncio.gather(self._task, return_exceptions=True)
        self._task = None

    async def _run(self) -> None:
        while True:
            await _tick(self.logger)
            await asyncio.sleep(app_settings.SEVENTV_SYNC_INTERVAL_SECONDS)


async def get_seventv_status(session: AsyncSession) -> dict:
    streamer_id = await resolve_primary_streamer_id(session)
    settings = await get_or_create_settings(session, streamer_id)
    active = int(
        (
            await session.execute(
                select(func.count(SevenTvPoolEntry.id)).where(
                    SevenTvPoolEntry.settings_id == settings.id,
                    SevenTvPoolEntry.removed_at.is_(None),
                )
            )
        ).scalar_one()
    )
    from database.models import TwitchStreamerAuthorization

    twitch_token_row = await session.get(TwitchStreamerAuthorization, streamer_id)
    await session.commit()
    return {
        "enabled": bool(settings.enabled),
        "seventv_token_connected": bool(app_settings.SEVENTV_TOKEN),
        "streamer_token_connected": twitch_token_row is not None and bool(twitch_token_row.access_token_encrypted),
        "emote_set_id": settings.emote_set_id,
        "pool_size": settings.pool_size,
        "pool_active": active,
        "reward_cost": settings.reward_cost,
        "reward_configured": bool(settings.twitch_reward_id),
    }


async def set_seventv_enabled(session: AsyncSession, enabled: bool) -> dict:
    streamer_id = await resolve_primary_streamer_id(session)
    settings = await get_or_create_settings(session, streamer_id)
    if enabled:
        if not app_settings.SEVENTV_TOKEN:
            raise SevenTvError("SEVENTV_TOKEN не настроен")
        if not settings.emote_set_id:
            raise SevenTvError("Сначала укажите ID набора смайликов 7TV")
        _, broadcaster_id, twitch_token = await _context(session)
        settings.enabled = True
        settings.updated_at = _utcnow()
        await session.flush()
        await _sync_reward(session, settings, TwitchVipApi(twitch_token), broadcaster_id)
    else:
        settings.enabled = False
        settings.updated_at = _utcnow()
    await session.commit()
    return await get_seventv_status(session)


async def update_seventv_settings(session: AsyncSession, values: dict) -> dict:
    streamer_id = await resolve_primary_streamer_id(session)
    settings = await get_or_create_settings(session, streamer_id)
    for key, value in values.items():
        if key in {"emote_set_id", "pool_size", "reward_cost"}:
            setattr(settings, key, value)
    settings.updated_at = _utcnow()
    await session.flush()
    if settings.enabled:
        _, broadcaster_id, twitch_token = await _context(session)
        await _sync_reward(session, settings, TwitchVipApi(twitch_token), broadcaster_id)
    await session.commit()
    return await get_seventv_status(session)
