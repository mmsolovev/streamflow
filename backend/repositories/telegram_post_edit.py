"""Queries for the Telegram post-stream editing admin section."""
from __future__ import annotations

from datetime import datetime, timedelta
from hashlib import blake2s

from sqlalchemy import func, literal_column, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from utils.time_utils import utc_now_naive
from database.models import (
    Stream,
    StreamRecording,
    TelegramAnnouncement,
    TelegramAnnouncementMedia,
    TelegramAnnouncementVod,
    TelegramPostEditOperation,
    TelegramPostEditSettings,
    MediaAsset,
)
from services.media_asset_service import public_asset_url
from telegram import post_edit_store, vod_jobs


async def get_settings(session: AsyncSession) -> TelegramPostEditSettings:
    return await post_edit_store.get_settings(session)


async def panel_version(session: AsyncSession, run_id: int | None) -> str:
    """Short-lived change indicator. Never fetch message bodies or render previews here."""
    job = TelegramAnnouncementVod
    settings = TelegramPostEditSettings
    # Resolve the latest job before joining related rows, in the same snapshot.
    target = select(job.id, job.announcement_id, job.recording_id,
                    literal_column("xmin::text").label("revision"))
    if run_id is not None:
        target = target.where(job.id == run_id)
    else:
        target = target.order_by(job.stream_ended_at.desc().nulls_last(), job.id.desc())
    row = target.limit(1).subquery()
    query = (
        select(row.c.id, row.c.revision, *(
            literal_column(f"{model.__tablename__}.xmin::text")
            for model in (settings, TelegramAnnouncement, StreamRecording)
        ))
        .outerjoin(settings, settings.id == post_edit_store.SETTINGS_ID)
        .outerjoin(TelegramAnnouncement, TelegramAnnouncement.id == row.c.announcement_id)
        .outerjoin(StreamRecording, StreamRecording.id == row.c.recording_id)
    )
    result = (await session.execute(query)).one_or_none()
    return blake2s(str(tuple(result) if result else ()).encode(), digest_size=12).hexdigest()


def _runs_query():
    return (
        select(TelegramAnnouncementVod, Stream, StreamRecording)
        .outerjoin(Stream, Stream.external_id == TelegramAnnouncementVod.stream_id)
        .outerjoin(
            StreamRecording,
            StreamRecording.id == TelegramAnnouncementVod.recording_id,
        )
    )


async def list_runs(session: AsyncSession, limit: int = 30):
    result = await session.execute(
        _runs_query()
        .order_by(
            TelegramAnnouncementVod.stream_ended_at.desc().nulls_last(),
            TelegramAnnouncementVod.id.desc(),
        )
        .limit(limit)
    )
    return result.all()


async def list_runs_page(
    session: AsyncSession,
    *,
    limit: int = 30,
    offset: int = 0,
) -> tuple[list, int]:
    total = int(
        (await session.execute(
            select(func.count()).select_from(TelegramAnnouncementVod)
        )).scalar_one()
        or 0
    )
    result = await session.execute(
        _runs_query()
        .order_by(
            TelegramAnnouncementVod.stream_ended_at.desc().nulls_last(),
            TelegramAnnouncementVod.id.desc(),
        )
        .offset(max(offset, 0))
        .limit(max(limit, 1))
    )
    return result.all(), total


async def get_run(session: AsyncSession, run_id: int, *, lock=False):
    query = _runs_query().where(TelegramAnnouncementVod.id == run_id)
    if lock:
        query = query.with_for_update(of=TelegramAnnouncementVod).execution_options(populate_existing=True)
    result = await session.execute(query)
    return result.first()


async def latest_run(session: AsyncSession):
    rows = await list_runs(session, limit=1)
    return rows[0] if rows else None


async def list_announcements(session: AsyncSession, limit: int = 50):
    since = utc_now_naive() - timedelta(days=30)
    result = await session.execute(
        select(TelegramAnnouncement)
        .where(
            TelegramAnnouncement.posted_at >= since,
            TelegramAnnouncement.status != "skipped",
        )
        .order_by(TelegramAnnouncement.posted_at.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def list_announcements_page(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    search: str | None = None,
) -> tuple[list[TelegramAnnouncement], int]:
    conditions = []
    if search and search.strip():
        value = f"%{search.strip()}%"
        conditions.append(
            or_(
                TelegramAnnouncement.text_snapshot.ilike(value),
                TelegramAnnouncement.caption_snapshot.ilike(value),
                TelegramAnnouncement.original_text.ilike(value),
                TelegramAnnouncement.original_caption.ilike(value),
            )
        )

    base = select(TelegramAnnouncement).where(*conditions)
    total = int(
        (await session.execute(
            select(func.count()).select_from(base.subquery())
        )).scalar_one()
        or 0
    )
    result = await session.execute(
        base.order_by(TelegramAnnouncement.posted_at.desc(), TelegramAnnouncement.id.desc())
        .offset(max(offset, 0))
        .limit(max(limit, 1))
    )
    return list(result.scalars().all()), total


async def announcement_images(
    session: AsyncSession,
    announcement_ids: list[int],
) -> dict[int, str]:
    if not announcement_ids:
        return {}
    result = await session.execute(
        select(TelegramAnnouncementMedia.announcement_id, MediaAsset)
        .join(MediaAsset, MediaAsset.id == TelegramAnnouncementMedia.asset_id)
        .where(
            TelegramAnnouncementMedia.announcement_id.in_(announcement_ids),
            TelegramAnnouncementMedia.role == "photo",
            TelegramAnnouncementMedia.position == 0,
        )
    )
    return {
        int(announcement_id): url
        for announcement_id, asset in result.all()
        if (url := public_asset_url(asset))
    }


async def announcement_bindings(
    session: AsyncSession,
    announcement_ids: list[int],
) -> dict[int, list[tuple]]:
    if not announcement_ids:
        return {}
    result = await session.execute(
        select(TelegramAnnouncementVod, Stream, StreamRecording)
        .outerjoin(Stream, Stream.external_id == TelegramAnnouncementVod.stream_id)
        .outerjoin(
            StreamRecording,
            or_(
                StreamRecording.id == TelegramAnnouncementVod.recording_id,
                (
                    (StreamRecording.twitch_stream_id == TelegramAnnouncementVod.stream_id)
                    & (StreamRecording.source == "twitch")
                    & StreamRecording.is_available.is_(True)
                ),
            ),
        )
        .where(TelegramAnnouncementVod.announcement_id.in_(announcement_ids))
        .order_by(
            TelegramAnnouncementVod.announcement_id,
            TelegramAnnouncementVod.stream_started_at,
            StreamRecording.id,
        )
    )
    grouped: dict[int, list[tuple]] = {}
    seen: set[tuple[int, int | None]] = set()
    for job, stream, recording in result.all():
        key = (int(job.id), int(recording.id) if recording is not None else None)
        if key in seen:
            continue
        seen.add(key)
        grouped.setdefault(int(job.announcement_id), []).append((job, stream, recording))
    return grouped


async def job_recordings(
    session: AsyncSession,
    jobs: list,
) -> dict[int, list[StreamRecording]]:
    """Return all known Twitch recordings for each VOD job/broadcast."""
    if not jobs:
        return {}
    result = await session.execute(
        select(TelegramAnnouncementVod.id, StreamRecording)
        .join(
            StreamRecording,
            or_(
                StreamRecording.id == TelegramAnnouncementVod.recording_id,
                (
                    (StreamRecording.twitch_stream_id == TelegramAnnouncementVod.stream_id)
                    & (StreamRecording.source == "twitch")
                    & StreamRecording.is_available.is_(True)
                ),
            ),
        )
        .where(TelegramAnnouncementVod.id.in_([int(job.id) for job in jobs]))
        .order_by(TelegramAnnouncementVod.id, StreamRecording.id)
    )
    grouped: dict[int, list[StreamRecording]] = {}
    seen: set[tuple[int, int]] = set()
    for job_id, recording in result.all():
        key = (int(job_id), int(recording.id))
        if key in seen:
            continue
        seen.add(key)
        grouped.setdefault(int(job_id), []).append(recording)
    return grouped


async def get_announcement(session: AsyncSession, announcement_id: int):
    return await session.get(TelegramAnnouncement, announcement_id)


async def nearest_stream_for_announcement(
    session: AsyncSession,
    *,
    posted_at: datetime,
    exclude_stream_id: str | None = None,
) -> Stream | None:
    """Find the stream whose start is nearest to a Telegram announcement.

    The automatic matcher uses the same one-hour-before/one-hour-after window.
    This is only a recovery path for a missing VOD job; it must not guess across
    an unrelated day or silently change an existing stream's Twitch id.
    """
    window_start = posted_at - timedelta(hours=1)
    window_end = posted_at + timedelta(minutes=60)
    query = select(Stream).where(
        Stream.external_id.is_not(None),
        Stream.started_at >= window_start,
        Stream.started_at <= window_end,
    )
    if exclude_stream_id is not None:
        query = query.where(Stream.external_id != str(exclude_stream_id))

    result = await session.execute(query)
    candidates = [stream for stream in result.scalars().all() if stream.started_at]
    if not candidates:
        return None
    return min(
        candidates,
        key=lambda stream: abs((stream.started_at - posted_at).total_seconds()),
    )


async def set_target(
    session: AsyncSession,
    *,
    run_id: int,
    announcement_id: int,
    delay_seconds: int,
) -> None:
    now = utc_now_naive()
    await session.execute(
        update(TelegramAnnouncementVod)
        .where(TelegramAnnouncementVod.id == run_id)
        .values(
            announcement_id=announcement_id,
            selected_by_admin=True,
            status="waiting",
            # Manual selection must never enter the automatic Telegram
            # publishing queue.  The editor explicitly starts a VOD check,
            # then explicitly starts publishing if the result is correct.
            check_at=None,
            last_error=None,
            updated_at=now,
        )
    )


async def latest_applied_operation(session: AsyncSession, run_id: int):
    result = await session.execute(
        select(TelegramPostEditOperation)
        .where(
            TelegramPostEditOperation.job_id == run_id,
            TelegramPostEditOperation.kind == "publish",
            TelegramPostEditOperation.status == "applied",
        )
        .order_by(TelegramPostEditOperation.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def list_operations(
    session: AsyncSession,
    run_id: int,
    *,
    limit: int = 20,
) -> list[TelegramPostEditOperation]:
    result = await session.execute(
        select(TelegramPostEditOperation)
        .where(TelegramPostEditOperation.job_id == run_id)
        .order_by(TelegramPostEditOperation.id.desc())
        .limit(max(limit, 1))
    )
    return list(result.scalars().all())


async def urls_for_announcement(session: AsyncSession, announcement_id: int) -> list[str]:
    return await vod_jobs.resolved_urls(session, announcement_id)


def announcement_preview(announcement: TelegramAnnouncement) -> str:
    text = announcement.caption_snapshot or announcement.text_snapshot or ""
    text = " ".join(text.split())
    return text[:240]
