from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.schemas.calendar import CalendarEvent
from database.models import Game, GameMetadataIGDB, Stream, game_recommendations


async def list_events(session: AsyncSession, start: datetime, end: datetime) -> list[CalendarEvent]:
    streams = await session.execute(
        select(Stream.id, Stream.title, Stream.started_at)
        .where(Stream.started_at >= start, Stream.started_at < end)
        .order_by(Stream.started_at, Stream.id)
    )
    # Match the Releases catalog, including recommendations released in past months.
    released = GameMetadataIGDB.release_date
    releases = await session.execute(
        select(Game.id, Game.name, released)
        .join(GameMetadataIGDB, GameMetadataIGDB.game_id == Game.id)
        .where(Game.id.in_(select(game_recommendations.c.game_id)),
               released >= start, released < end)
        .order_by(released, Game.name, Game.id)
    )
    return [
        CalendarEvent(kind="streams", id=id_, title=title or "Стрим Tabula", starts_at=when)
        for id_, title, when in streams
    ] + [
        CalendarEvent(kind="releases", id=id_, title=name, starts_at=when)
        for id_, name, when in releases
    ]
