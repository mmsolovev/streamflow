"""Aggregate exact chat tokens for the selected 7TV aliases."""
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import SevenTvEvent, SevenTvSwitch, SevenTvSync, User
from services.seventv_usage import UsageWindow


async def usage_history(session: AsyncSession, streamer_id: int, start: datetime):
    channel = await session.scalar(select(User.twitch_user_id).where(User.id == streamer_id))
    state = await session.get(SevenTvSync, channel)
    switches = (await session.scalars(select(SevenTvSwitch).where(
        SevenTvSwitch.channel == channel,
    ).order_by(SevenTvSwitch.created_at, SevenTvSwitch.id))).all()
    events = (await session.scalars(select(SevenTvEvent).where(
        SevenTvEvent.channel == channel,
    ).order_by(SevenTvEvent.created_at, SevenTvEvent.id))).all()
    stale = not state or not state.synced_at or state.failed or (
        datetime.now(UTC).replace(tzinfo=None) - state.synced_at > timedelta(minutes=30)
    )
    return switches, events, stale or not events or start < events[0].created_at


async def count_mentions(
    session: AsyncSession, streamer_id: int, windows: list[UsageWindow], start: datetime, end: datetime,
) -> dict[str, int]:
    if not windows:
        return {}
    rows = await session.execute(text(r"""
        SELECT names.emote_id, count(*)
        FROM chat_messages AS m
        CROSS JOIN LATERAL string_to_table(translate(m.message, E'\t\r\n', '   '), ' ') AS tokens(word)
        JOIN unnest(CAST(:aliases AS text[]), CAST(:ids AS text[]),
                    CAST(:starts AS timestamp[]), CAST(:ends AS timestamp[]))
          AS names(alias, emote_id, since, until)
          ON alias = word AND m.created_at >= since AND m.created_at < until
        WHERE m.streamer_id = :streamer AND m.created_at >= :start AND m.created_at < :end
          AND m.deleted_at IS NULL AND NOT m.is_command
        GROUP BY names.emote_id
    """), dict(aliases=[w.alias for w in windows], ids=[w.emote_id for w in windows],
             starts=[w.start for w in windows], ends=[w.end for w in windows],
             streamer=streamer_id, start=start, end=end))
    return dict(rows.all())


async def search_history(session: AsyncSession, channel: str, query: str, set_id: str | None, page: int):
    event = SevenTvEvent
    scope = [event.channel == channel]
    if set_id:
        scope.append(event.set_id == set_id)
    if query:
        # Include removals without an alias and other renames of the same emote.
        matching = select(event.emote_id).where(*scope, or_(*(
            field.icontains(query, autoescape=True)
            for field in (event.emote_id, event.alias, event.old_alias)
        )))
        scope.append(event.emote_id.in_(matching))
    state = await session.get(SevenTvSync, channel)
    size = 50
    rows = (await session.execute(
        select(event, func.count().over()).where(*scope)
        .order_by(event.created_at.desc(), event.id.desc()).offset((page - 1) * size).limit(size)
    )).all()
    total = rows[0][1] if rows else 0
    return dict(items=[item for item, _ in rows], total=total, has_more=total > page * size,
                synced_at=state.synced_at if state else None, failed=bool(state and state.failed))
