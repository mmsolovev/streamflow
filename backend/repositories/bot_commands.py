"""Visibility-aware command catalog and usage statistics."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncSession

from backend.repositories.list_query import ListQuery
from database.models import BotCommand, BotCommandAlias, CommandUsageLog
from services.authz_service import Actor, Capability
from services.command_registry import COMMAND_PAGE_INFO

_SORT_COLUMNS = {
    "name": BotCommand.name,
    "description": BotCommand.description,
    "bot": BotCommand.bot_name,
    "access": BotCommand.access_level,
}

_ACCESS_ORDER = {"user": 0, "editor": 1, "admin": 2}


def _is_admin(actor: Actor | None) -> bool:
    return bool(actor and actor.can_command(Capability.ADMIN_COMMANDS))


def _allowed_levels(actor: Actor | None) -> tuple[str, ...]:
    if _is_admin(actor):
        return ("user", "editor", "admin")
    if actor and actor.can_command(Capability.EDIT_TABLES):
        return ("user", "editor")
    return ("user",)


def _can_view_level(access_level: str | None, actor: Actor | None) -> bool:
    level = access_level if access_level in _ACCESS_ORDER else "user"
    return _ACCESS_ORDER[level] <= max(
        (_ACCESS_ORDER[value] for value in _allowed_levels(actor)),
        default=0,
    )


def _page_info(name: str) -> dict:
    return COMMAND_PAGE_INFO.get(name, {})


def _catalog_conditions(actor: Actor | None) -> list:
    conditions = [BotCommand.access_level.in_(_allowed_levels(actor))]
    if not _is_admin(actor):
        conditions.extend([BotCommand.is_visible.is_(True), BotCommand.is_active.is_(True)])
    return conditions


async def public_command_catalog(session: AsyncSession) -> list[dict]:
    """The guest export needs aliases and examples, but no usage statistics."""
    alias = BotCommandAlias.alias
    rows = await session.execute(
        select(BotCommand.name, BotCommand.bot_name, BotCommand.description, BotCommand.examples,
               func.array_agg(aggregate_order_by(alias, alias)).filter(alias.is_not(None)).label("aliases"))
        .outerjoin(BotCommandAlias, BotCommandAlias.command_id == BotCommand.id)
        .where(*_catalog_conditions(None))
        .group_by(BotCommand.id)
        .order_by(BotCommand.name, BotCommand.id)
    )
    return [
        dict(name=row.name, bot_name=row.bot_name, description=row.description,
             aliases=row.aliases or [], examples=row.examples or _page_info(row.name).get("examples") or [])
        for row in rows
    ]


async def list_bot_commands(
    session: AsyncSession,
    *,
    limit: int,
    offset: int,
    query: ListQuery | None = None,
    actor: Actor | None = None,
) -> tuple[list[dict], int, int, dict[str, int]]:
    """Return active visible commands for the actor and admin-managed rows to admins."""
    query = query or ListQuery()
    conditions = _catalog_conditions(actor)

    condition = query.text_condition(
        (BotCommand.name, BotCommand.description, BotCommand.bot_name)
    )
    count_conditions = list(conditions)
    if condition is not None:
        count_conditions.append(condition)

    usage_counts = (
        select(
            CommandUsageLog.command_id.label("command_id"),
            func.count().label("usage_count"),
        )
        .group_by(CommandUsageLog.command_id)
        .subquery()
    )
    popularity_rank = func.row_number().over(
        order_by=(
            func.coalesce(usage_counts.c.usage_count, 0).desc(),
            BotCommand.name.asc(),
            BotCommand.id.asc(),
        )
    ).label("rank")
    base = (
        select(
            BotCommand.id,
            BotCommand.name,
            BotCommand.description,
            BotCommand.bot_name,
            BotCommand.is_visible,
            BotCommand.is_active,
            BotCommand.access_level,
            func.coalesce(usage_counts.c.usage_count, 0).label("usage_count"),
            popularity_rank,
        )
        .outerjoin(usage_counts, usage_counts.c.command_id == BotCommand.id)
        .where(*conditions)
    )
    total_all = int(
        (
            await session.execute(
                select(func.count()).select_from(BotCommand).where(*conditions)
            )
        ).scalar_one()
        or 0
    )
    total = int(
        (
            await session.execute(
                select(func.count()).select_from(BotCommand).where(*count_conditions)
            )
        ).scalar_one()
        or 0
    )
    bots = int(
        (
            await session.execute(
                select(func.count(func.distinct(BotCommand.bot_name)))
                .select_from(BotCommand)
                .where(*conditions)
            )
        ).scalar_one()
        or 0
    )
    if condition is not None:
        base = base.where(condition)

    sort_column = _SORT_COLUMNS.get(query.sort or "", BotCommand.name)
    if query.sort == "usage":
        sort_column = func.coalesce(usage_counts.c.usage_count, 0)
    order = sort_column.desc() if query.is_desc else sort_column.asc()
    rows = (
        await session.execute(
            base.order_by(order, BotCommand.name.asc(), BotCommand.id.asc())
            .offset(offset)
            .limit(limit)
        )
    ).all()

    items = []
    for row in rows:
        fallback = _page_info(row.name)
        items.append(
            {
                "id": int(row.id),
                "name": row.name,
                "description": row.description,
                "bot_name": row.bot_name,
                "is_visible": bool(row.is_visible),
                "is_active": bool(row.is_active),
                "access_level": row.access_level or fallback.get("access_level", "user"),
                "usage_count": int(row.usage_count or 0),
                "rank": int(row.rank or 0),
            }
        )
    return items, total, total_all, {"total": total_all, "bots": bots}


async def get_bot_command_detail(
    session: AsyncSession,
    *,
    command_name: str,
    actor: Actor | None,
) -> dict | None:
    name = command_name.strip().casefold().lstrip("!")
    if not name:
        return None
    result = await session.execute(
        select(BotCommand)
        .outerjoin(
            BotCommandAlias,
            BotCommandAlias.command_id == BotCommand.id,
        )
        .where(
            or_(
                func.lower(BotCommand.name) == name,
                func.lower(BotCommandAlias.alias) == name,
            )
        )
        .order_by(BotCommand.id)
        .limit(1)
    )
    command = result.scalars().first()
    if command is None or not _can_view_level(command.access_level, actor):
        return None
    admin = _is_admin(actor)
    if not admin and (not command.is_visible or not command.is_active):
        return None

    aliases = (
        await session.execute(
            select(BotCommandAlias.alias)
            .where(BotCommandAlias.command_id == command.id)
            .order_by(BotCommandAlias.alias)
        )
    ).scalars().all()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    cutoff = now - timedelta(days=30)
    stats = (
        await session.execute(
            select(
                func.count(),
                func.count(func.distinct(CommandUsageLog.user_id)),
                func.max(CommandUsageLog.created_at),
                func.count()
                .filter(CommandUsageLog.created_at >= cutoff)
                .label("last_30_days"),
            ).where(CommandUsageLog.command_id == command.id)
        )
    ).one()
    month_expr = func.date_trunc("month", CommandUsageLog.created_at)
    months = (
        await session.execute(
            select(month_expr, func.count())
            .where(
                CommandUsageLog.command_id == command.id,
                CommandUsageLog.created_at >= now - timedelta(days=365),
            )
            .group_by(month_expr)
            .order_by(month_expr)
        )
    ).all()
    fallback = _page_info(command.name)
    return {
        "id": int(command.id),
        "name": command.name,
        "description": command.description,
        "details": command.details or fallback.get("details") or command.description,
        "examples": list(command.examples or fallback.get("examples") or []),
        "aliases": list(aliases),
        "bot_name": command.bot_name,
        "access_level": command.access_level or fallback.get("access_level", "user"),
        "is_visible": bool(command.is_visible),
        "is_active": bool(command.is_active),
        "usage_count": int(stats[0] or 0),
        "usage_last_30_days": int(stats[3] or 0),
        "unique_users": int(stats[1] or 0),
        "last_used_at": stats[2],
        "usage_by_month": [
            {"month": month.strftime("%Y-%m"), "count": int(count)}
            for month, count in months
        ],
    }
