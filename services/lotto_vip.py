"""Manage lotto prizes through the shared VIP registry."""
import asyncio
import logging
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from services.vip_ownership import Owner, VipAccount, rejected
from services.twitch.tokens import get_streamer_access_token
from database.db import AsyncSessionLocal
from database.models import LottoTicket, User
from services.lotto_service import LottoConflict
from services.streamer_service import resolve_primary_streamer_id
from services.twitch.vip import TwitchVipApi, TwitchVipError
from utils.time_utils import utc_now_naive

logger = logging.getLogger(__name__)
LEASE = timedelta(minutes=2)
BATCH_SIZE = 20
RESET = dict(vip_requested_at=None, vip_until=None, broadcaster_id=None, vip_failures=0)


async def _client(session):
    streamer_id = await resolve_primary_streamer_id(session)
    streamer = await session.get(User, streamer_id)
    if not streamer or not streamer.twitch_user_id:
        raise TwitchVipError("Нет привязки Twitch")
    token = await get_streamer_access_token(session, streamer_id)
    await session.commit()
    return TwitchVipApi(token), streamer.twitch_user_id


async def _transition(session, ticket_id, revision, status, next_at=None, **values):
    """Compare and swap. A late response must never overwrite a newer decision."""
    owner = Owner("lotto", ticket_id)
    if status is None:
        account = (await session.execute(
            select(LottoTicket.broadcaster_id, LottoTicket.twitch_id).where(LottoTicket.id == ticket_id)
        )).one_or_none()
    result = (await session.execute(
        update(LottoTicket)
        .where(LottoTicket.id == ticket_id, LottoTicket.vip_revision == revision)
        .values(vip_status=status, vip_next_at=next_at, vip_revision=revision + 1, **values)
        .returning(LottoTicket.broadcaster_id, LottoTicket.twitch_id)
    )).one_or_none()
    if result is None:
        await session.rollback()
        raise LottoConflict("Статус VIP изменился. Обновите историю победителей.")
    if status in (None, "manual", "expired"):
        await VipAccount(*(result if status else account)).release(session, owner)
    elif status == "active":
        if not await VipAccount(*result).owned_by(session, owner):
            await session.rollback()
            raise LottoConflict("Источник VIP изменился. Требуется ручная сверка.")
    await session.commit()
    return revision + 1


async def _winner(session, ticket_id):
    ticket = await session.scalar(
        select(LottoTicket).where(LottoTicket.id == ticket_id, LottoTicket.won.is_(True))
        .execution_options(populate_existing=True)
    )
    if not ticket or ticket.vip_status:
        raise LottoConflict("Нужен выигрышный билет без выданного приза.")
    return ticket


async def _reserve(session, ticket, days, channel):
    now = utc_now_naive()
    until = now + timedelta(days=days)
    if not await VipAccount(channel, ticket.twitch_id).reserve(session, Owner("lotto", ticket.id)):
        await session.commit()
        raise LottoConflict("У победителя уже есть VIP или идёт проверка. Срок не изменён.")
    try:
        revision = await _transition(
            session, ticket.id, ticket.vip_revision, "checking", now + LEASE,
            vip_requested_at=now, vip_until=until, broadcaster_id=channel,
        )
    except IntegrityError as exc:
        await session.rollback()
        if getattr(exc.orig, "sqlstate", None) != "23505":
            raise
        raise LottoConflict("У участника уже есть приз или незавершённая проверка.") from exc
    return revision, until


async def grant(session, ticket_id, days, *, client_factory=None):
    ticket = await _winner(session, ticket_id)
    user = ticket.twitch_id
    api, channel = await (client_factory or _client)(session)
    revision, until = await _reserve(session, ticket, days, channel)

    try:
        if await api.is_vip(channel, user):
            raise LottoConflict("У победителя уже есть VIP. Срок не изменён.")
    except Exception:
        await _transition(session, ticket_id, revision, None, **RESET)
        raise

    revision = await _transition(session, ticket_id, revision, "pending", utc_now_naive() + LEASE)
    try:
        await VipAccount(channel, user).grant(session, Owner("lotto", ticket_id), api)
    except Exception as exc:
        if rejected(exc):
            await _transition(session, ticket_id, revision, None, **RESET)
        else:
            await _transition(session, ticket_id, revision, "review")
        raise
    await _transition(session, ticket_id, revision, "active", until)


async def decide(session, ticket_id, revision, decision):
    """The host checks Twitch independently. This action only changes local ownership."""
    ticket = await session.scalar(
        select(LottoTicket).where(LottoTicket.id == ticket_id, LottoTicket.won.is_(True))
        .execution_options(populate_existing=True)
    )
    if not ticket or ticket.vip_revision != revision:
        raise LottoConflict("Статус VIP изменился. Обновите историю победителей.")
    if decision == "manual" and ticket.vip_status in ("active", "review"):
        await _transition(session, ticket_id, revision, "manual", vip_failures=0)
    elif decision == "confirm" and ticket.vip_status == "review" and ticket.vip_until:
        await _transition(session, ticket_id, revision, "active", ticket.vip_until, vip_failures=0)
    else:
        raise LottoConflict("Для этого приза действие недоступно.")


async def expire(session, ticket_id, *, client_factory=None):
    now = utc_now_naive()
    ticket = await session.scalar(
        select(LottoTicket).where(LottoTicket.id == ticket_id, LottoTicket.vip_next_at <= now)
        .with_for_update(skip_locked=True).execution_options(populate_existing=True)
    )
    if not ticket:
        await session.commit()
        return
    revision = ticket.vip_revision
    if ticket.vip_status == "checking":
        # No mutation was dispatched. A stale checker cannot enter pending after this.
        await _transition(session, ticket_id, revision, None, **RESET)
        return
    if ticket.vip_status != "active" or not ticket.vip_until:
        # Ambiguous POST/DELETE after cancellation, process death or failed commit.
        await _transition(session, ticket_id, revision, "review")
        return

    user, owner, failures = ticket.twitch_id, ticket.broadcaster_id, ticket.vip_failures
    if not await VipAccount(owner, user).owned_by(session, Owner("lotto", ticket_id)):
        await _transition(session, ticket_id, revision, "review")
        return
    if ticket.vip_until > now:
        await _transition(session, ticket_id, revision, "active", ticket.vip_until)
        return
    revision = await _transition(session, ticket_id, revision, "active", now + LEASE)
    try:
        api, channel = await (client_factory or _client)(session)
        if owner != channel:
            await _transition(session, ticket_id, revision, "review")
            return
        present = await api.is_vip(channel, user)
    except LottoConflict:
        raise
    except Exception:
        await session.rollback()
        delay = timedelta(minutes=min(60, 2 ** min(failures, 6)))
        await _transition(session, ticket_id, revision, "active", utc_now_naive() + delay,
                          vip_failures=failures + 1)
        raise
    if present:
        revision = await _transition(session, ticket_id, revision, "removing", utc_now_naive() + LEASE)
        try:
            await VipAccount(channel, user).revoke(session, Owner("lotto", ticket_id), api)
        except Exception:
            await _transition(session, ticket_id, revision, "review")
            raise
    await _transition(session, ticket_id, revision, "expired", vip_failures=0)


async def process_due(*, client_factory=None):
    async with AsyncSessionLocal() as session:
        due = list(await session.scalars(
            select(LottoTicket.id).where(LottoTicket.vip_next_at <= utc_now_naive())
            .order_by(LottoTicket.vip_next_at, LottoTicket.id).limit(BATCH_SIZE)
        ))
    for ticket_id in due:
        try:
            async with AsyncSessionLocal() as session:
                await expire(session, ticket_id, client_factory=client_factory)
        except LottoConflict:
            logger.info("Lotto prize %s changed during check", ticket_id)
        except Exception:
            logger.exception("Cannot reconcile lotto prize %s", ticket_id)


async def prize_loop(*, client_factory=None):
    while True:
        try:
            await process_due(client_factory=client_factory)
        except Exception:
            logger.exception("Cannot check lotto prizes")
        await asyncio.sleep(60)
