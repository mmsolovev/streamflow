"""Channel-points rewards and durable queue for «Воровство випок».

The service deliberately uses the broadcaster's separate streamer token. It
only removes VIPs represented by ``VipStealPoolEntry`` and never scans or
modifies the channel's other VIPs.
"""
from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass
from datetime import datetime, timezone

import aiohttp
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

import config.settings as app_settings
from backend.config import get_backend_settings
from backend.security.twitch_tokens import get_streamer_access_token
from database.db import AsyncSessionLocal
from database.models import (
    TwitchReward,
    TwitchRewardRedemption,
    User,
    UserProfile,
    VipHistory,
    VipStealAttempt,
    VipStealPoolEntry,
    VipStealSettings,
)
from services.streamer_service import resolve_primary_streamer_id
from utils.logger import get_logger


class TwitchVipError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class RewardSpec:
    key: str
    title: str
    cost_attr: str
    chance: int | None = None
    timeout_attr: str | None = None


REWARD_SPECS = (
    RewardSpec("base", "Получить VIP статус", "base_reward_cost"),
    RewardSpec("steal_20", "Своровать випку (шанс 20%)", "steal_20_cost", 20, "timeout_20_seconds"),
    RewardSpec("steal_40", "Своровать випку (шанс 40%)", "steal_40_cost", 40, "timeout_40_seconds"),
    RewardSpec("steal_60", "Своровать випку (шанс 60%)", "steal_60_cost", 60, "timeout_60_seconds"),
    RewardSpec("steal_80", "Своровать випку (шанс 80%)", "steal_80_cost", 80, "timeout_80_seconds"),
)
REWARD_TITLES = {spec.title: spec for spec in REWARD_SPECS}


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


class TwitchVipApi:
    """Small Helix client using only the broadcaster's streamer token."""

    def __init__(self, token: str):
        settings = get_backend_settings()
        if not settings.twitch_client_id:
            raise TwitchVipError("TWITCH_CLIENT_ID/CLIENT_ID is not configured")
        self.client_id = settings.twitch_client_id
        self.token = token
        self.base = "https://api.twitch.tv/helix"

    def _headers(self) -> dict[str, str]:
        return {
            "Client-Id": self.client_id,
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }

    async def _request(self, method: str, path: str, *, params=None, json=None, expected=(200,)):
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as client:
            async with client.request(
                method,
                f"{self.base}/{path.lstrip('/')}",
                headers=self._headers(),
                params=params,
                json=json,
            ) as response:
                body = await response.json(content_type=None)
                if response.status not in expected:
                    raise TwitchVipError(
                        f"Twitch {method} {path} returned HTTP {response.status}: {str(body)[:300]}",
                        response.status,
                    )
                return body

    async def list_rewards(self, broadcaster_id: str) -> list[dict]:
        body = await self._request(
            "GET",
            "channel_points/custom_rewards",
            params={"broadcaster_id": broadcaster_id, "only_manageable_rewards": "true"},
        )
        return body.get("data") or []

    async def create_reward(
        self,
        broadcaster_id: str,
        title: str,
        cost: int,
        *,
        prompt: str | None = None,
        user_input_required: bool = False,
    ) -> dict:
        body = await self._request(
            "POST",
            "channel_points/custom_rewards",
            params={"broadcaster_id": broadcaster_id},
            json={
                "title": title,
                "cost": cost,
                "prompt": prompt or "Награда механики «Воровство випок».",
                "is_enabled": True,
                "is_user_input_required": user_input_required,
                "should_redemptions_skip_request_queue": False,
                "background_color": "#9147FF",
            },
        )
        return (body.get("data") or [{}])[0]

    async def update_reward(
        self,
        broadcaster_id: str,
        reward_id: str,
        *,
        cost: int,
        paused: bool,
        prompt: str | None = None,
        user_input_required: bool | None = None,
    ) -> dict:
        payload = {
            "cost": cost,
            "is_paused": paused,
            "should_redemptions_skip_request_queue": False,
        }
        if prompt is not None:
            payload["prompt"] = prompt
        if user_input_required is not None:
            payload["is_user_input_required"] = user_input_required
        body = await self._request(
            "PATCH",
            "channel_points/custom_rewards",
            params={"broadcaster_id": broadcaster_id, "id": reward_id},
            json=payload,
        )
        return (body.get("data") or [{}])[0]

    async def list_unfulfilled(self, broadcaster_id: str, reward_id: str) -> list[dict]:
        body = await self._request(
            "GET",
            "channel_points/custom_rewards/redemptions",
            params={
                "broadcaster_id": broadcaster_id,
                "reward_id": reward_id,
                "status": "UNFULFILLED",
                "first": "50",
            },
        )
        return body.get("data") or []

    async def update_redemption(self, broadcaster_id: str, reward_id: str, redemption_id: str, status: str):
        await self._request(
            "PATCH",
            "channel_points/custom_rewards/redemptions",
            params={
                "broadcaster_id": broadcaster_id,
                "reward_id": reward_id,
                "id": redemption_id,
            },
            json={"status": status},
        )

    async def add_vip(self, broadcaster_id: str, user_id: str) -> None:
        await self._request(
            "POST",
            "channels/vips",
            params={"broadcaster_id": broadcaster_id, "user_id": user_id},
            expected=(204,),
        )

    async def remove_vip(self, broadcaster_id: str, user_id: str) -> None:
        await self._request(
            "DELETE",
            "channels/vips",
            params={"broadcaster_id": broadcaster_id, "user_id": user_id},
            expected=(204,),
        )

    async def timeout(self, broadcaster_id: str, moderator_id: str, user_id: str, seconds: int) -> None:
        await self._request(
            "POST",
            "moderation/bans",
            params={"broadcaster_id": broadcaster_id, "moderator_id": moderator_id},
            json={"data": {"user_id": user_id, "duration": seconds, "reason": "Неудачная попытка украсть VIP"}},
        )


def _setting_defaults() -> dict:
    return {
        "pool_size": app_settings.VIP_STEAL_POOL_SIZE,
        "base_reward_cost": app_settings.VIP_STEAL_BASE_REWARD_COST,
        "steal_20_cost": app_settings.VIP_STEAL_20_COST,
        "steal_40_cost": app_settings.VIP_STEAL_40_COST,
        "steal_60_cost": app_settings.VIP_STEAL_60_COST,
        "steal_80_cost": app_settings.VIP_STEAL_80_COST,
        "timeout_20_seconds": app_settings.VIP_STEAL_20_TIMEOUT_SECONDS,
        "timeout_40_seconds": app_settings.VIP_STEAL_40_TIMEOUT_SECONDS,
        "timeout_60_seconds": app_settings.VIP_STEAL_60_TIMEOUT_SECONDS,
        "timeout_80_seconds": app_settings.VIP_STEAL_80_TIMEOUT_SECONDS,
    }


async def get_or_create_settings(session: AsyncSession, streamer_id: int) -> VipStealSettings:
    row = (
        await session.execute(select(VipStealSettings).where(VipStealSettings.streamer_id == streamer_id))
    ).scalar_one_or_none()
    if row is None:
        now = _utcnow()
        row = VipStealSettings(streamer_id=streamer_id, created_at=now, updated_at=now, **_setting_defaults())
        session.add(row)
        await session.flush()
    return row


async def _context(session: AsyncSession):
    streamer_id = await resolve_primary_streamer_id(session)
    streamer = await session.get(User, streamer_id)
    if streamer is None or not streamer.twitch_user_id:
        raise TwitchVipError("Основной стример не найден в Twitch")
    token = await get_streamer_access_token(session, streamer_id)
    await session.commit()
    return streamer_id, str(streamer.twitch_user_id), token


async def _ensure_user(session: AsyncSession, twitch_id: str, login: str, display_name: str) -> User:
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
    profile.twitch_url = f"https://twitch.tv/{login}" if login else profile.twitch_url
    profile.last_seen_at = now
    profile.updated_at = now
    return user


async def _sync_rewards(session: AsyncSession, settings: VipStealSettings, api: TwitchVipApi, broadcaster_id: str) -> dict[str, TwitchReward]:
    active_count = int(
        (await session.execute(
            select(func.count(VipStealPoolEntry.id)).where(
                VipStealPoolEntry.settings_id == settings.id,
                VipStealPoolEntry.revoked_at.is_(None),
            )
        )).scalar_one()
    )
    api_rewards = {str(row.get("id")): row for row in await api.list_rewards(broadcaster_id)}
    by_title = {str(row.get("title") or ""): row for row in api_rewards.values()}
    result: dict[str, TwitchReward] = {}
    for spec in REWARD_SPECS:
        db_reward = (
            await session.execute(
                select(TwitchReward).where(
                    TwitchReward.streamer_id == settings.streamer_id,
                    TwitchReward.title == spec.title,
                )
            )
        ).scalar_one_or_none()
        remote = api_rewards.get(str(db_reward.twitch_reward_id)) if db_reward else None
        if remote is None:
            remote = by_title.get(spec.title)
        if remote is None:
            remote = await api.create_reward(broadcaster_id, spec.title, int(getattr(settings, spec.cost_attr)))
        if not remote or not remote.get("id"):
            raise TwitchVipError(f"Не удалось синхронизировать награду {spec.title}")

        paused = not settings.enabled or (
            (spec.key == "base" and active_count >= settings.pool_size)
            or (spec.key != "base" and active_count < settings.pool_size)
        )
        current_cost = int(getattr(settings, spec.cost_attr))
        if int(remote.get("cost") or 0) != current_cost or bool(remote.get("is_paused")) != paused:
            remote = await api.update_reward(
                broadcaster_id,
                str(remote["id"]),
                cost=current_cost,
                paused=paused,
            )

        if db_reward is None:
            db_reward = TwitchReward(
                streamer_id=settings.streamer_id,
                twitch_reward_id=str(remote["id"]),
                title=spec.title,
                prompt="Награда механики «Воровство випок».",
                cost=current_cost,
                is_enabled=not paused,
                is_paused=paused,
                background_color="#9147FF",
                synced_at=_utcnow(),
                created_at=_utcnow(),
            )
            session.add(db_reward)
        else:
            db_reward.twitch_reward_id = str(remote["id"])
            db_reward.cost = current_cost
            db_reward.is_enabled = not paused
            db_reward.is_paused = paused
            db_reward.synced_at = _utcnow()
        result[spec.key] = db_reward
    await session.flush()
    return result


async def _ingest_redemptions(
    session: AsyncSession,
    settings: VipStealSettings,
    rewards: dict[str, TwitchReward],
    api: TwitchVipApi,
    broadcaster_id: str,
) -> int:
    inserted = 0
    for key, reward in rewards.items():
        for remote in await api.list_unfulfilled(broadcaster_id, reward.twitch_reward_id):
            twitch_id = str(remote.get("id") or "").strip()
            if not twitch_id:
                continue
            exists = (
                await session.execute(
                    select(TwitchRewardRedemption).where(TwitchRewardRedemption.twitch_redemption_id == twitch_id)
                )
            ).scalar_one_or_none()
            if exists is not None:
                continue
            user_data = remote.get("user") or {}
            twitch_user_id = str(user_data.get("id") or "").strip()
            if not twitch_user_id:
                continue
            user = await _ensure_user(
                session,
                twitch_user_id,
                str(user_data.get("login") or "").strip().casefold(),
                str(user_data.get("display_name") or user_data.get("login") or "").strip(),
            )
            redeemed_at = _parse_twitch_time(remote.get("redeemed_at"))
            local = TwitchRewardRedemption(
                reward_id=reward.id,
                user_id=user.id,
                streamer_id=settings.streamer_id,
                twitch_redemption_id=twitch_id,
                user_input=remote.get("user_input") or None,
                redeemed_at=redeemed_at,
                status="UNFULFILLED",
            )
            session.add(local)
            await session.flush()
            spec = REWARD_TITLES[reward.title]
            session.add(
                VipStealAttempt(
                    settings_id=settings.id,
                    redemption_id=local.id,
                    user_id=user.id,
                    # Для базовой награды шанс означает «всегда успешно».
                    chance_percent=spec.chance or 100,
                    timeout_seconds=int(getattr(settings, spec.timeout_attr)) if spec.timeout_attr else 0,
                    status="queued",
                    queued_at=redeemed_at,
                )
            )
            inserted += 1
    await session.commit()
    return inserted


async def _claim_attempt(session: AsyncSession, settings_id: int) -> VipStealAttempt | None:
    attempt = (
        await session.execute(
            select(VipStealAttempt)
            .where(
                VipStealAttempt.settings_id == settings_id,
                VipStealAttempt.status.in_(["queued", "awaiting_fulfillment"]),
            )
            .order_by(VipStealAttempt.queued_at, VipStealAttempt.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
    ).scalar_one_or_none()
    if attempt is None:
        return None
    attempt.status = "processing"
    attempt.processing_started_at = _utcnow()
    await session.commit()
    return attempt


async def _refund(
    session: AsyncSession,
    api: TwitchVipApi,
    broadcaster_id: str,
    redemption: TwitchRewardRedemption,
    *,
    reason: str,
) -> None:
    try:
        await api.update_redemption(
            broadcaster_id,
            (await session.get(TwitchReward, redemption.reward_id)).twitch_reward_id,
            redemption.twitch_redemption_id,
            "CANCELED",
        )
    except TwitchVipError as exc:
        raise TwitchVipError(f"{reason}; возврат баллов не выполнен: {exc}") from exc
    redemption.status = "CANCELED"


async def _fulfill(session: AsyncSession, api: TwitchVipApi, broadcaster_id: str, redemption: TwitchRewardRedemption) -> None:
    reward = await session.get(TwitchReward, redemption.reward_id)
    await api.update_redemption(broadcaster_id, reward.twitch_reward_id, redemption.twitch_redemption_id, "FULFILLED")
    redemption.status = "FULFILLED"
    redemption.fulfilled_at = _utcnow()


async def _process_attempt(
    session: AsyncSession,
    settings: VipStealSettings,
    attempt: VipStealAttempt,
    api: TwitchVipApi,
    broadcaster_id: str,
) -> None:
    redemption = await session.get(TwitchRewardRedemption, attempt.redemption_id)
    user = await session.get(User, attempt.user_id)
    if redemption is None or user is None:
        attempt.status = "failed"
        attempt.error_message = "Локальная запись награды не найдена"
        attempt.processed_at = _utcnow()
        await session.commit()
        return

    if attempt.status == "processing" and attempt.pool_entry_id:
        try:
            await _fulfill(session, api, broadcaster_id, redemption)
            attempt.status = "completed"
            attempt.processed_at = _utcnow()
            await session.commit()
        except Exception as exc:
            attempt.status = "awaiting_fulfillment"
            attempt.error_message = str(exc)[:1000]
            await session.commit()
        return

    reward = await session.get(TwitchReward, redemption.reward_id)
    if reward is not None and reward.title == REWARD_SPECS[0].title:
        # Наполнение пула: добавляем только нового участника и записываем VIP
        # в локальный пул до обработки следующей кражи.
        existing_entry = (
            await session.execute(
                select(VipStealPoolEntry).where(
                    VipStealPoolEntry.settings_id == settings.id,
                    VipStealPoolEntry.user_id == user.id,
                    VipStealPoolEntry.revoked_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        active_count = int(
            (await session.execute(
                select(func.count(VipStealPoolEntry.id)).where(
                    VipStealPoolEntry.settings_id == settings.id,
                    VipStealPoolEntry.revoked_at.is_(None),
                )
            )).scalar_one()
        )
        if existing_entry is not None or active_count >= settings.pool_size or not user.twitch_user_id:
            await _refund(session, api, broadcaster_id, redemption, reason="Пул VIP уже заполнен или пользователь уже в пуле")
            attempt.status = "refunded"
            attempt.processed_at = _utcnow()
            await session.commit()
            return
        try:
            await api.add_vip(broadcaster_id, str(user.twitch_user_id))
            entry = VipStealPoolEntry(
                settings_id=settings.id,
                user_id=user.id,
                source_redemption_id=redemption.id,
                granted_at=_utcnow(),
            )
            session.add(entry)
            await session.flush()
            attempt.pool_entry_id = entry.id
            session.add(
                VipHistory(
                    streamer_id=settings.streamer_id,
                    user_id=user.id,
                    granted_at=entry.granted_at,
                    reason="vip_steal_pool",
                )
            )
            await _fulfill(session, api, broadcaster_id, redemption)
            attempt.status = "completed"
            attempt.processed_at = _utcnow()
            await session.commit()
        except Exception as exc:
            if attempt.pool_entry_id:
                attempt.status = "awaiting_fulfillment"
                attempt.error_message = str(exc)[:1000]
            else:
                try:
                    await _refund(session, api, broadcaster_id, redemption, reason="Не удалось выдать VIP")
                    attempt.status = "refunded"
                    attempt.processed_at = _utcnow()
                except Exception as refund_exc:
                    attempt.status = "queued"
                    attempt.error_message = str(refund_exc)[:1000]
            await session.commit()
        return

    pool_entry = (
        await session.execute(
            select(VipStealPoolEntry)
            .where(VipStealPoolEntry.settings_id == settings.id, VipStealPoolEntry.revoked_at.is_(None))
            .order_by(VipStealPoolEntry.granted_at, VipStealPoolEntry.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
    ).scalar_one_or_none()
    if pool_entry is None:
        await _refund(session, api, broadcaster_id, redemption, reason="В пуле нет VIP для кражи")
        attempt.status = "refunded"
        attempt.processed_at = _utcnow()
        await session.commit()
        return

    old_user = await session.get(User, pool_entry.user_id)
    if old_user is None or not old_user.twitch_user_id or not user.twitch_user_id:
        await _refund(session, api, broadcaster_id, redemption, reason="Не найден Twitch ID участника пула")
        attempt.status = "refunded"
        attempt.processed_at = _utcnow()
        await session.commit()
        return

    already_in_pool = (
        await session.execute(
            select(VipStealPoolEntry).where(
                VipStealPoolEntry.settings_id == settings.id,
                VipStealPoolEntry.user_id == user.id,
                VipStealPoolEntry.revoked_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if already_in_pool is not None:
        await _refund(session, api, broadcaster_id, redemption, reason="Пользователь уже находится в VIP-пуле")
        attempt.status = "refunded"
        attempt.processed_at = _utcnow()
        await session.commit()
        return

    if random.randint(1, 100) > attempt.chance_percent:
        try:
            await api.timeout(broadcaster_id, broadcaster_id, str(user.twitch_user_id), attempt.timeout_seconds)
            await _fulfill(session, api, broadcaster_id, redemption)
        except Exception as exc:
            await _refund(session, api, broadcaster_id, redemption, reason=f"Не удалось применить штраф: {exc}")
            attempt.status = "refunded"
            attempt.error_message = str(exc)[:1000]
            attempt.processed_at = _utcnow()
            await session.commit()
            return
        attempt.status = "failed_chance"
        attempt.processed_at = _utcnow()
        await session.commit()
        return

    try:
        await api.remove_vip(broadcaster_id, str(old_user.twitch_user_id))
        try:
            await api.add_vip(broadcaster_id, str(user.twitch_user_id))
        except Exception:
            # Сначала стараемся вернуть именно старого участника пула. В БД
            # его статус меняется только после успешной замены.
            await api.add_vip(broadcaster_id, str(old_user.twitch_user_id))
            raise
        new_entry = VipStealPoolEntry(
            settings_id=settings.id,
            user_id=user.id,
            source_redemption_id=redemption.id,
            granted_at=_utcnow(),
        )
        session.add(new_entry)
        await session.flush()
        pool_entry.revoked_at = _utcnow()
        pool_entry.revoke_reason = "stolen"
        attempt.pool_entry_id = new_entry.id
        session.add(
            VipHistory(
                streamer_id=settings.streamer_id,
                user_id=user.id,
                granted_at=new_entry.granted_at,
                reason="vip_steal_pool",
            )
        )
        old_history = (
            await session.execute(
                select(VipHistory)
                .where(
                    VipHistory.streamer_id == settings.streamer_id,
                    VipHistory.user_id == old_user.id,
                    VipHistory.revoked_at.is_(None),
                    VipHistory.reason == "vip_steal_pool",
                )
                .order_by(VipHistory.granted_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if old_history is not None:
            old_history.revoked_at = _utcnow()
        await _fulfill(session, api, broadcaster_id, redemption)
        attempt.status = "completed"
        attempt.processed_at = _utcnow()
        await session.commit()
    except Exception as exc:
        attempt.status = "awaiting_fulfillment" if attempt.pool_entry_id else "refunded"
        attempt.error_message = str(exc)[:1000]
        attempt.processed_at = None if attempt.status == "awaiting_fulfillment" else _utcnow()
        if attempt.status == "refunded":
            try:
                await _refund(session, api, broadcaster_id, redemption, reason="Ошибка обработки кражи")
            except Exception as refund_exc:
                attempt.status = "queued"
                attempt.error_message = str(refund_exc)[:1000]
        await session.commit()


async def _worker_tick(logger) -> None:
    async with AsyncSessionLocal() as session:
        try:
            streamer_id = await resolve_primary_streamer_id(session)
            settings = await get_or_create_settings(session, streamer_id)
            await session.commit()
            if not settings.enabled:
                return
            streamer_id, broadcaster_id, token = await _context(session)
            api = TwitchVipApi(token)
            async with AsyncSessionLocal() as work_session:
                settings = await work_session.get(VipStealSettings, settings.id)
                rewards = await _sync_rewards(work_session, settings, api, broadcaster_id)
                inserted = await _ingest_redemptions(work_session, settings, rewards, api, broadcaster_id)
                attempt = await _claim_attempt(work_session, settings.id)
                if attempt is not None:
                    # A rollback expires ORM attributes, including the primary key.
                    attempt_id = attempt.id
                    try:
                        await _process_attempt(work_session, settings, attempt, api, broadcaster_id)
                    except Exception as exc:
                        # Не оставляем запись навсегда в processing, если
                        # упал Helix-вызов возврата или транзакция. Следующий
                        # тик повторит операцию и не потеряет redemption.
                        await work_session.rollback()
                        stuck = await work_session.get(VipStealAttempt, attempt_id)
                        if stuck is not None and stuck.status == "processing":
                            stuck.status = "queued"
                            stuck.error_message = str(exc)[:1000]
                            await work_session.commit()
                        logger.warning("[VIP] attempt %s returned to queue: %s", attempt_id, exc)
                if inserted:
                    logger.info("[VIP] queued %s new channel-points redemption(s)", inserted)
        except Exception:
            logger.exception("[VIP] synchronization tick failed")


class VipStealWorker:
    def __init__(self):
        self.logger = get_logger("vip_steal")
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._task = asyncio.create_task(self._run(), name="vip-steal-worker")
        self.logger.info("[VIP] worker started (interval=%ss)", app_settings.VIP_STEAL_SYNC_INTERVAL_SECONDS)

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        await asyncio.gather(self._task, return_exceptions=True)
        self._task = None

    async def _run(self) -> None:
        while True:
            await _worker_tick(self.logger)
            await asyncio.sleep(app_settings.VIP_STEAL_SYNC_INTERVAL_SECONDS)


async def get_vip_status(session: AsyncSession) -> dict:
    streamer_id = await resolve_primary_streamer_id(session)
    settings = await get_or_create_settings(session, streamer_id)
    active = int(
        (await session.execute(
            select(func.count(VipStealPoolEntry.id)).where(
                VipStealPoolEntry.settings_id == settings.id,
                VipStealPoolEntry.revoked_at.is_(None),
            )
        )).scalar_one()
    )
    from database.models import TwitchStreamerAuthorization

    token_row = await session.get(TwitchStreamerAuthorization, streamer_id)
    await session.commit()
    return {
        "enabled": bool(settings.enabled),
        "token_connected": token_row is not None and bool(token_row.access_token_encrypted),
        "pool_size": settings.pool_size,
        "pool_active": active,
        "mode": "steal" if active >= settings.pool_size else "fill",
        "base_reward_cost": settings.base_reward_cost,
        "steal_costs": {
            "20": settings.steal_20_cost,
            "40": settings.steal_40_cost,
            "60": settings.steal_60_cost,
            "80": settings.steal_80_cost,
        },
        "timeouts": {
            "20": settings.timeout_20_seconds,
            "40": settings.timeout_40_seconds,
            "60": settings.timeout_60_seconds,
            "80": settings.timeout_80_seconds,
        },
    }


async def set_vip_enabled(session: AsyncSession, enabled: bool) -> dict:
    streamer_id = await resolve_primary_streamer_id(session)
    settings = await get_or_create_settings(session, streamer_id)
    if enabled:
        try:
            _, broadcaster_id, token = await _context(session)
            api = TwitchVipApi(token)
            settings.enabled = True
            settings.updated_at = _utcnow()
            await session.flush()
            await _sync_rewards(session, settings, api, broadcaster_id)
        except Exception:
            await session.rollback()
            raise
    else:
        settings.enabled = False
        settings.updated_at = _utcnow()
        await session.flush()
        # Не оставляем созданные Twitch-награды доступными после выключения.
        # При уже удалённом токене локальный флаг всё равно выключается, а
        # предупреждение попадёт в лог — восстановить паузу можно после
        # повторной авторизации streamer-токена.
        try:
            _, broadcaster_id, token = await _context(session)
            await _sync_rewards(session, settings, TwitchVipApi(token), broadcaster_id)
        except Exception as exc:
            get_logger("vip_steal").warning("[VIP] could not pause Twitch rewards while disabling: %s", exc)
    await session.commit()
    return await get_vip_status(session)


async def update_vip_settings(session: AsyncSession, values: dict[str, int]) -> dict:
    """Save admin-edited values and sync Twitch rewards when they are active."""
    streamer_id = await resolve_primary_streamer_id(session)
    settings = await get_or_create_settings(session, streamer_id)
    allowed = {
        "pool_size",
        "base_reward_cost",
        "steal_20_cost",
        "steal_40_cost",
        "steal_60_cost",
        "steal_80_cost",
        "timeout_20_seconds",
        "timeout_40_seconds",
        "timeout_60_seconds",
        "timeout_80_seconds",
    }
    for key, value in values.items():
        if key in allowed:
            setattr(settings, key, int(value))
    settings.updated_at = _utcnow()
    await session.flush()

    if settings.enabled:
        # Пока механика включена, изменение стоимости/размера пула требует
        # доступного streamer-токена и сразу обновляет Twitch-награды.
        _, broadcaster_id, token = await _context(session)
        await _sync_rewards(session, settings, TwitchVipApi(token), broadcaster_id)

    await session.commit()
    return await get_vip_status(session)
