"""Channel-points rewards and durable queue for «Воровство випок».

The service deliberately uses the broadcaster's separate streamer token. It
only removes VIPs represented by ``VipStealPoolEntry`` and never scans or
modifies the channel's other VIPs.
"""
from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass

import aiohttp
from sqlalchemy import Text, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

import config.settings as app_settings
from services.twitch.vip import TwitchVipApi, TwitchVipError
from services.twitch.tokens import get_streamer_access_token
from database.db import AsyncSessionLocal
from utils.time_utils import parse_twitch_time, utc_now_naive
from services.vip_ownership import Owner, VipAccount, rejected
from services.reward_queue import require_review, checkpoint, claim_reward, lock_claim, recover_failure
from database.models import (
    TwitchReward,
    TwitchRewardRedemption,
    User,
    UserProfile,
    VipOwnership,
    VipHistory,
    VipStealAttempt,
    VipStealPoolEntry,
    VipStealSettings,
)
from services.streamer_service import resolve_primary_streamer_id
from utils.logger import get_logger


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
        now = utc_now_naive()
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
    now = utc_now_naive()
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
                synced_at=utc_now_naive(),
                created_at=utc_now_naive(),
            )
            session.add(db_reward)
        else:
            db_reward.twitch_reward_id = str(remote["id"])
            db_reward.cost = current_cost
            db_reward.is_enabled = not paused
            db_reward.is_paused = paused
            db_reward.synced_at = utc_now_naive()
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
            redeemed_at = parse_twitch_time(remote.get("redeemed_at"))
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
    return await claim_reward(session, VipStealAttempt, settings_id, utc_now_naive())


class RefundFailed(TwitchVipError):
    """Helix rejected the cancellation before a reward was granted."""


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
    except (TwitchVipError, TimeoutError, aiohttp.ClientError) as exc:
        raise RefundFailed(f"{reason}; возврат баллов не выполнен: {exc}") from exc
    redemption.status = "CANCELED"


async def _fulfill(session: AsyncSession, api: TwitchVipApi, broadcaster_id: str, redemption: TwitchRewardRedemption) -> None:
    reward = await session.get(TwitchReward, redemption.reward_id)
    await api.update_redemption(broadcaster_id, reward.twitch_reward_id, redemption.twitch_redemption_id, "FULFILLED")
    redemption.status = "FULFILLED"
    redemption.fulfilled_at = utc_now_naive()


async def _confirm_attempt(
    session: AsyncSession, attempt: VipStealAttempt, api: TwitchVipApi,
    broadcaster_id: str, redemption: TwitchRewardRedemption,
) -> None:
    timeout_applied = attempt.status == "confirming_timeout"
    try:
        await _fulfill(session, api, broadcaster_id, redemption)
        attempt.status = "failed_chance" if timeout_applied else "completed"
        attempt.error_message = None
        attempt.processed_at = utc_now_naive()
    except Exception as exc:
        attempt.status = "retry_timeout" if timeout_applied else "awaiting_fulfillment"
        attempt.error_message = str(exc)[:1000]
    await session.commit()


async def _retire(session, settings, entry, reason):
    entry.revoked_at = utc_now_naive()
    entry.revoke_reason = reason
    history = await session.scalar(
        select(VipHistory).where(
            VipHistory.streamer_id == settings.streamer_id, VipHistory.user_id == entry.user_id,
            VipHistory.revoked_at.is_(None), VipHistory.reason == "vip_steal_pool",
        ).order_by(VipHistory.granted_at.desc()).limit(1)
    )
    if history:
        history.revoked_at = entry.revoked_at


async def _pool_full(session, settings, reward, active, capacity):
    count = await session.scalar(select(func.count()).select_from(active.subquery()))
    inflight = await session.scalar(
        select(func.count()).select_from(VipStealAttempt)
        .join(TwitchRewardRedemption, TwitchRewardRedemption.id == VipStealAttempt.redemption_id)
        .where(VipStealAttempt.settings_id == settings.id,
               VipStealAttempt.status.in_(("applying", "needs_review")),
               VipStealAttempt.pool_entry_id.is_(None),
               TwitchRewardRedemption.reward_id == reward.id)
    )
    return count + inflight >= capacity


async def _reserve_swap(session, active, broadcaster_id, swap):
    candidate = (await session.execute(
        active.add_columns(User.twitch_user_id)
        .join(User, User.id == VipStealPoolEntry.user_id)
        .join(VipOwnership, (VipOwnership.broadcaster_id == broadcaster_id)
              & (VipOwnership.twitch_id == User.twitch_user_id)
              & (VipOwnership.source == "pool")
              & (VipOwnership.reference == cast(VipStealPoolEntry.id, Text)))
        .order_by(VipStealPoolEntry.granted_at, VipStealPoolEntry.id)
        .limit(1).with_for_update(of=VipStealPoolEntry, skip_locked=True)
    )).one_or_none()
    if not candidate:
        return None, None
    entry, old_id = candidate
    previous = VipAccount(broadcaster_id, old_id)
    if not await previous.transfer(session, Owner("pool", entry.id), swap):
        return None, None
    return entry, previous


async def _process_attempt(
    session: AsyncSession,
    settings: VipStealSettings,
    attempt: VipStealAttempt,
    api: TwitchVipApi,
    broadcaster_id: str,
    *, roll: int | None = None,
) -> None:
    if not await lock_claim(session, attempt):
        return
    redemption = await session.get(TwitchRewardRedemption, attempt.redemption_id)
    user = await session.get(User, attempt.user_id)
    if redemption is None or user is None:
        attempt.status = "failed"
        attempt.error_message = "Локальная запись награды не найдена"
        attempt.processed_at = utc_now_naive()
        await session.commit()
        return

    if attempt.status == "confirming_timeout" or attempt.pool_entry_id:
        await _confirm_attempt(session, attempt, api, broadcaster_id, redemption)
        return

    async def cancel(reason):
        if attempt.status != "refunding":
            await checkpoint(session, attempt, "refunding", utc_now_naive())
        try:
            await _refund(session, api, broadcaster_id, redemption, reason=reason)
        except RefundFailed as exc:
            attempt.status = "retry_refund"
            attempt.error_message = str(exc)[:1000]
        else:
            attempt.status = "refunded"
            attempt.error_message = reason
            attempt.processed_at = utc_now_naive()
        await session.commit()

    if attempt.status == "refunding":
        await cancel("Повтор возврата баллов")
        return

    reward = await session.get(TwitchReward, redemption.reward_id)
    base = reward.title == REWARD_SPECS[0].title
    target = VipAccount(broadcaster_id, user.twitch_user_id)
    pending = Owner("pool_attempt", attempt.id)
    swap = Owner("pool_swap", attempt.id)
    pool_entry = previous = None

    # Serialize capacity checks only until reservations are committed.
    capacity = await session.scalar(
        select(VipStealSettings.pool_size).where(VipStealSettings.id == settings.id).with_for_update()
    )
    active = select(VipStealPoolEntry).where(
        VipStealPoolEntry.settings_id == settings.id, VipStealPoolEntry.revoked_at.is_(None),
    )
    if (not user.twitch_user_id
            or await session.scalar(active.where(VipStealPoolEntry.user_id == user.id))
            or not await target.reserve(session, pending)):
        await cancel("VIP уже есть или недоступен")
        return

    async def release_reservations(*, missing=False):
        if not await target.release(session, pending):
            raise RuntimeError("VIP reservation lost")
        if previous:
            if missing:
                await _retire(session, settings, pool_entry, "missing")
                restored = await previous.release(session, swap)
            else:
                restored = await previous.transfer(session, swap, Owner("pool", pool_entry.id))
            if not restored:
                raise RuntimeError("VIP swap reservation lost")

    async def abandon(reason, *, missing=False):
        await release_reservations(missing=missing)
        await cancel(reason)

    if base:
        if await _pool_full(session, settings, reward, active, capacity):
            await abandon("Пул VIP заполнен")
            return
    else:
        pool_entry, previous = await _reserve_swap(session, active, broadcaster_id, swap)
        if not previous:
            await abandon("В пуле нет доступных VIP")
            return

    attempt.status = "applying"
    attempt.processing_started_at = utc_now_naive()
    await session.commit()

    async def review(message):
        if await lock_claim(session, attempt):
            require_review(attempt)
            attempt.error_message = message[:1000]
            await session.commit()

    try:
        present = await api.is_vip(broadcaster_id, target.twitch_id)
        missing = previous and not present and not await api.is_vip(broadcaster_id, previous.twitch_id)
    except Exception:
        if await lock_claim(session, attempt):
            await abandon("Ошибка проверки VIP")
        return
    if present or missing:
        if await lock_claim(session, attempt):
            await abandon("У зрителя уже есть VIP" if present else "VIP участника пула отсутствует",
                          missing=missing)
        return

    if not await lock_claim(session, attempt):
        return
    await session.commit()
    lost = previous and (roll if roll is not None else random.randint(1, 100)) > attempt.chance_percent
    removed = False
    try:
        if lost:
            await api.timeout(broadcaster_id, broadcaster_id, target.twitch_id, attempt.timeout_seconds)
        else:
            if previous:
                await previous.revoke(session, swap, api)
                removed = True
            await target.grant(session, pending, api)
    except Exception as exc:
        if not rejected(exc):
            await review(f"Неизвестен результат операции: {exc}")
            return
        if removed:
            try:
                await previous.grant(session, swap, api)
            except Exception as restore_error:
                await review(f"Не подтверждён возврат VIP: {restore_error}")
                return
        if await lock_claim(session, attempt):
            await abandon(f"Twitch отклонил операцию: {exc}")
        return

    if not await lock_claim(session, attempt):
        return
    if lost:
        await release_reservations()
        await checkpoint(session, attempt, "confirming_timeout", utc_now_naive())
    else:
        entry = VipStealPoolEntry(settings_id=settings.id, user_id=user.id,
                                  source_redemption_id=redemption.id, granted_at=utc_now_naive())
        session.add(entry)
        await session.flush()
        if not await target.transfer(session, pending, Owner("pool", entry.id)):
            raise RuntimeError("VIP reservation lost")
        if previous:
            if not await previous.release(session, swap):
                raise RuntimeError("VIP swap reservation lost")
            await _retire(session, settings, pool_entry, "stolen")
        attempt.pool_entry_id = entry.id
        session.add(VipHistory(streamer_id=settings.streamer_id, user_id=user.id,
                               granted_at=entry.granted_at, reason="vip_steal_pool"))
        await checkpoint(session, attempt, "processing", utc_now_naive())
    await _confirm_attempt(session, attempt, api, broadcaster_id, redemption)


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
                        await recover_failure(
                            work_session, VipStealAttempt, attempt_id, exc,
                        )
                        logger.warning("[VIP] attempt %s interrupted: %s", attempt_id, exc)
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


async def channel_client(session):
    _, broadcaster_id, token = await _context(session)
    return TwitchVipApi(token), broadcaster_id


async def set_vip_enabled(session: AsyncSession, enabled: bool, *, client_factory=None) -> dict:
    streamer_id = await resolve_primary_streamer_id(session)
    settings = await get_or_create_settings(session, streamer_id)
    if enabled:
        try:
            api, broadcaster_id = await (client_factory or channel_client)(session)
            settings.enabled = True
            settings.updated_at = utc_now_naive()
            await session.flush()
            await _sync_rewards(session, settings, api, broadcaster_id)
        except Exception:
            await session.rollback()
            raise
    else:
        settings.enabled = False
        settings.updated_at = utc_now_naive()
        await session.flush()
        # Не оставляем созданные Twitch-награды доступными после выключения.
        # При уже удалённом токене локальный флаг всё равно выключается, а
        # предупреждение попадёт в лог — восстановить паузу можно после
        # повторной авторизации streamer-токена.
        try:
            api, broadcaster_id = await (client_factory or channel_client)(session)
            await _sync_rewards(session, settings, api, broadcaster_id)
        except Exception as exc:
            get_logger("vip_steal").warning("[VIP] could not pause Twitch rewards while disabling: %s", exc)
    await session.commit()
    return await get_vip_status(session)


async def update_vip_settings(session: AsyncSession, values: dict[str, int], *, client_factory=None) -> dict:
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
    settings.updated_at = utc_now_naive()
    await session.flush()

    if settings.enabled:
        # Пока механика включена, изменение стоимости/размера пула требует
        # доступного streamer-токена и сразу обновляет Twitch-награды.
        api, broadcaster_id = await (client_factory or channel_client)(session)
        await _sync_rewards(session, settings, api, broadcaster_id)

    await session.commit()
    return await get_vip_status(session)
