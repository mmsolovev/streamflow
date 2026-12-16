"""Queries for the authenticated chat log viewer."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import ChatMessage, UserProfile
from services.authz_service import Actor, Capability

_DISPLAY_TIMEZONE = ZoneInfo("Europe/Moscow")
_CHANNEL_STREAMER_LABEL = "Tabula"


def _utc_bounds(log_date: date) -> tuple[datetime, datetime]:
    """Convert the requested Moscow calendar day to naive UTC DB bounds."""
    start = datetime.combine(log_date, time.min, tzinfo=_DISPLAY_TIMEZONE)
    end = start + timedelta(days=1)
    return (
        start.astimezone(timezone.utc).replace(tzinfo=None),
        end.astimezone(timezone.utc).replace(tzinfo=None),
    )


async def list_chat_logs(
    session: AsyncSession,
    *,
    actor: Actor,
    streamer_id: int,
    log_date: date,
    user_login: str | None,
    text: str | None,
    limit: int,
    offset: int,
) -> tuple[list[dict], int]:
    """Return messages visible to the actor for one channel day.

    Staff with ``EDIT_TABLES`` can search the whole channel. Other users are
    always restricted by their authenticated database user id; the client
    supplied login is deliberately ignored for access control.
    """
    start_at, end_at = _utc_bounds(log_date)
    conditions = [
        ChatMessage.streamer_id == streamer_id,
        ChatMessage.created_at >= start_at,
        ChatMessage.created_at < end_at,
    ]

    can_view_all = actor.can(Capability.EDIT_TABLES)
    if not can_view_all:
        conditions.append(ChatMessage.user_id == actor.user_id)
    elif user_login and user_login.strip():
        normalized_login = user_login.strip().casefold()
        conditions.append(
            or_(
                func.lower(UserProfile.login) == normalized_login,
                func.lower(UserProfile.display_name) == normalized_login,
            )
        )

    if text and text.strip():
        conditions.append(ChatMessage.message.ilike(f"%{text.strip()}%"))

    joined_from = ChatMessage.__table__.outerjoin(
        UserProfile.__table__,
        (UserProfile.user_id == ChatMessage.user_id)
        & UserProfile.is_current.is_(True),
    )
    total = int(
        (
            await session.execute(
                select(func.count())
                .select_from(joined_from)
                .where(*conditions)
            )
        ).scalar_one()
        or 0
    )

    query: Select = (
        select(
            ChatMessage.id,
            ChatMessage.created_at,
            ChatMessage.message,
            UserProfile.login,
            UserProfile.display_name,
        )
        .select_from(joined_from)
        .where(*conditions)
        .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
        .offset(offset)
        .limit(limit)
    )
    rows = (await session.execute(query)).mappings().all()
    items = [
        {
            "id": int(row["id"]),
            "created_at": row["created_at"],
            "login": row["login"] or row["display_name"] or "unknown",
            "display_name": row["display_name"],
            "message": row["message"],
        }
        for row in rows
    ]
    return items, total


def channel_label() -> str:
    return _CHANNEL_STREAMER_LABEL

