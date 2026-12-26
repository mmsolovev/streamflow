from __future__ import annotations

"""
Load layer: writes targeting `streams` table (Stream).
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from database.models import Game, Stream, StreamTitle
from pipeline.ingest.twitchtracker_parser import TwitchTrackerStreamRow
from pipeline.load.load_participants import sync_stream_participants_from_titles
from pipeline.load.load_stream_games import sync_stream_games
from services.stream_tags import sync_many as sync_stream_tags
from utils.time_utils import tracker_to_utc


@dataclass(frozen=True, slots=True)
class SyncStats:
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    deleted: int = 0


async def sync_streams(
    session: AsyncSession,
    streams_data: list[TwitchTrackerStreamRow],
    game_cache: dict[str, Game],
    *,
    prune_missing: bool = False,
    sync_participants_from_title: bool = False,
) -> SyncStats:
    result = await session.execute(select(Stream).options(selectinload(Stream.stream_games)))
    all_streams = result.scalars().all()

    existing_by_external_id: dict[str, Stream] = {
        (stream.external_id or ""): stream
        for stream in all_streams
        if stream.external_id
    }

    existing_by_date: dict[datetime, Stream] = {
        stream.started_at: stream
        for stream in all_streams
        if stream.started_at
    }
    titles_by_stream: dict[int, list[str]] = {}
    if sync_participants_from_title:
        title_rows = await session.execute(select(StreamTitle.stream_id, StreamTitle.title))
        for stream_id, title in title_rows.all():
            if title:
                titles_by_stream.setdefault(int(stream_id), []).append(str(title))

    desired_external_ids: set[str] = set()
    processed_ids = set()
    stats = SyncStats()

    for data in streams_data:
        # Внешний id остаётся по локальной дате TT (legacy-идентичность),
        # а в БД пишется UTC, как у runtime.
        external_id = data.date.isoformat()
        desired_external_ids.add(external_id)
        started_at_utc = tracker_to_utc(data.date) or data.date

        stream = existing_by_external_id.get(external_id) or existing_by_date.get(started_at_utc)
        # A local timestamp can equal a different broadcast's UTC start.
        legacy = existing_by_date.get(data.date)
        if stream is None and legacy is not None and not legacy.external_id:
            stream = legacy
        created = False

        if stream is None:
            stream = Stream(external_id=external_id, started_at=started_at_utc, stream_games=[])
            session.add(stream)
            await session.flush()
            created = True
            existing_by_external_id[external_id] = stream
            existing_by_date[started_at_utc] = stream

        changed = created

        if stream.external_id != external_id:
            stream.external_id = external_id
            existing_by_external_id[external_id] = stream
            changed = True

        if stream.started_at != started_at_utc:
            existing_by_date.pop(stream.started_at, None)
            stream.started_at = started_at_utc
            existing_by_date[started_at_utc] = stream
            changed = True

        if (data.title or "").strip() and stream.title != data.title:
            stream.title = data.title
            changed = True

        duration_minutes = int(data.duration_hours * 60) if data.duration_hours else None
        if duration_minutes is not None and stream.duration_minutes != duration_minutes:
            stream.duration_minutes = duration_minutes
            changed = True

        if data.avg_viewers is not None and stream.avg_viewers != data.avg_viewers:
            stream.avg_viewers = data.avg_viewers
            changed = True

        if data.max_viewers is not None and stream.max_viewers != data.max_viewers:
            stream.max_viewers = data.max_viewers
            changed = True

        if data.followers is not None and stream.followers_gained != data.followers:
            stream.followers_gained = data.followers
            changed = True

        if data.views is not None and stream.views_gained != data.views:
            stream.views_gained = data.views
            changed = True

        if data.games and await sync_stream_games(session, stream, data.games, game_cache):
            changed = True

        if sync_participants_from_title:
            if await sync_stream_participants_from_titles(
                session,
                stream,
                [stream.title, data.title, *titles_by_stream.get(int(stream.id), [])],
            ):
                changed = True

        processed_ids.add(stream.id)

        if created:
            stats = SyncStats(added=stats.added + 1, updated=stats.updated, unchanged=stats.unchanged, deleted=stats.deleted)
        elif changed:
            stats = SyncStats(added=stats.added, updated=stats.updated + 1, unchanged=stats.unchanged, deleted=stats.deleted)
        else:
            stats = SyncStats(added=stats.added, updated=stats.updated, unchanged=stats.unchanged + 1, deleted=stats.deleted)

    await sync_stream_tags(session, processed_ids)
    if prune_missing:
        deleted = 0
        for stream in all_streams:
            if stream.external_id and stream.external_id not in desired_external_ids:
                await session.delete(stream)
                deleted += 1

        if deleted:
            stats = SyncStats(added=stats.added, updated=stats.updated, unchanged=stats.unchanged, deleted=stats.deleted + deleted)

    return stats


__all__ = [
    "SyncStats",
    "sync_streams",
]
