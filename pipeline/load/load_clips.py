"""PostgreSQL operations for the Twitch clip archive."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, update

from database.db import AsyncSessionLocal
from database.models import Clip, ClipSyncState, Stream, clip_tags
from pipeline.load.load_games import get_or_create_game
from services.user_service import get_or_create_user_by_twitch_id
from utils.time_utils import utc_now_naive


BACKFILL_STATE_KEY = "historical_backfill"


async def backfill_cursor() -> datetime | None:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(ClipSyncState.cursor_at).where(
                ClipSyncState.state_key == BACKFILL_STATE_KEY
            )
        )
        return result.scalar_one_or_none()


async def archive_streams() -> list[Stream]:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Stream).where(Stream.started_at.isnot(None)).order_by(Stream.started_at)
        )
        streams = list(result.scalars().all())
    return streams


async def clips_without_game() -> list[Clip]:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Clip).where(Clip.game_id.is_(None))
        )
        clips_to_fix = list(result.scalars().all())
    return clips_to_fix


async def assign_games(batch: list[Clip], api_clips: dict, game_name_map: dict) -> int:
    updated = 0
    async with AsyncSessionLocal() as session:
        for clip_record in batch:
            api_clip = api_clips.get(clip_record.external_id)
            if not api_clip:
                continue

            twitch_gid = api_clip.get("game_id", "")
            game_name = game_name_map.get(str(twitch_gid)) if twitch_gid else None
            if not game_name:
                continue

            game_id = await _get_or_create_game(session, game_name)
            if game_id:
                clip_record.game_id = game_id
                session.add(clip_record)
                updated += 1

        await session.commit()
    return updated


def _parse_dt(raw: str) -> datetime:
    raw = raw.replace("Z", "+00:00")
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


async def _get_or_create_game(session, game_name: str) -> int | None:
    if not game_name:
        return None
    cache = session.info.setdefault("clip_games", {})
    game = await get_or_create_game(session, cache, game_name, source="twitch_api")
    return game.id


async def _find_stream_for_clip(
    session, clip_dt: datetime, twitch_video_id: str | None = None
) -> int | None:
    if twitch_video_id:
        from database.models import StreamRecording

        result = await session.execute(
            select(StreamRecording.stream_id)
            .where(
                StreamRecording.source == "twitch",
                StreamRecording.twitch_video_id == twitch_video_id,
            )
            .order_by(StreamRecording.id.desc())
            .limit(1)
        )
        stream_id = result.scalar_one_or_none()
        if stream_id is not None:
            return int(stream_id)

    # A clip belongs to the last stream that had already started. This also
    # covers clips created between two broadcasts and clips whose VOD is gone.
    result = await session.execute(
        select(Stream.id)
        .where(Stream.started_at <= clip_dt)
        .order_by(Stream.started_at.desc())
        .limit(1)
    )
    row = result.first()
    return row[0] if row else None


async def persist_clip_batch(
    clips: list[dict], game_name_map: dict[str, str], *, archive: bool = False
) -> int:
    now = utc_now_naive()
    inserted = 0
    async with AsyncSessionLocal() as session:
        for clip in clips:
            external_id = str(clip.get("id") or "").strip()
            created_raw = clip.get("created_at")
            if not external_id or not created_raw:
                continue
            clip_dt = _parse_dt(created_raw)
            twitch_video_id = str(clip.get("video_id") or "").strip() or None

            existing_result = await session.execute(
                select(Clip).where(Clip.external_id == external_id).limit(1)
            )
            clip_record = existing_result.scalar_one_or_none()
            if archive and clip_record is not None:
                # Historical imports must preserve associations and deletion checks.
                clip_record.title = str(clip.get("title") or "")
                clip_record.views_count = int(clip.get("view_count") or 0)
                clip_record.duration_seconds = int(float(clip.get("duration") or 0))
                if twitch_video_id:
                    clip_record.twitch_video_id = twitch_video_id
                if clip.get("thumbnail_url") is not None:
                    clip_record.thumbnail_url = clip["thumbnail_url"]
                clip_record.synced_at = now
                continue
            stream_id = await _find_stream_for_clip(
                session, clip_dt, twitch_video_id
            )
            if stream_id is None and clip_record is not None:
                stream_id = int(clip_record.stream_id)
            if stream_id is None:
                continue

            twitch_game_id = str(clip.get("game_id") or "")
            game_name = game_name_map.get(twitch_game_id)
            game_id = (
                await _get_or_create_game(session, game_name)
                if game_name
                else None
            )

            creator_user_id = (
                int(clip_record.creator_user_id)
                if clip_record is not None and clip_record.creator_user_id is not None
                else None
            )
            creator_login = str(clip.get("creator_name") or "").strip().lower()
            creator_id = str(clip.get("creator_id") or "").strip()
            if creator_user_id is None and creator_login and creator_id:
                user = await get_or_create_user_by_twitch_id(
                    session,
                    twitch_user_id=creator_id,
                    login=creator_login,
                    display_name=str(clip.get("creator_name") or creator_login),
                )
                creator_user_id = int(user.id)

            values = {
                "title": str(clip.get("title") or ""),
                "url": str(clip.get("url") or ""),
                "thumbnail_url": clip.get("thumbnail_url"),
                "twitch_video_id": twitch_video_id,
                "created_at": clip_dt,
                "duration_seconds": int(float(clip.get("duration") or 0)),
                "views_count": int(clip.get("view_count") or 0),
                "synced_at": now,
                "last_checked_at": None if archive else now,
                "missing_checks": 0,
                "deleted_at": None,
            }
            if clip_record is None:
                clip_record = Clip(
                    external_id=external_id,
                    stream_id=stream_id,
                    game_id=game_id,
                    creator_user_id=creator_user_id,
                    **values,
                )
                session.add(clip_record)
                inserted += 1
            else:
                clip_record.stream_id = stream_id
                if game_id is not None:
                    clip_record.game_id = game_id
                if creator_user_id is not None:
                    clip_record.creator_user_id = creator_user_id
                for field, value in values.items():
                    if field in {"thumbnail_url", "twitch_video_id"} and value is None:
                        continue
                    setattr(clip_record, field, value)
                session.add(clip_record)
        await session.commit()
    return inserted


async def record_presence(batch: list[str], clips: list[dict], checked_at: datetime) -> set[str]:
    async with AsyncSessionLocal() as session:
        returned_ids = {
            str(clip.get("id")) for clip in clips if clip.get("id")
        }
        missing_ids = [
            external_id
            for external_id in batch
            if external_id not in returned_ids
        ]
        if returned_ids:
            await session.execute(
                update(Clip)
                .where(Clip.external_id.in_(returned_ids))
                .values(
                    last_checked_at=checked_at,
                    missing_checks=0,
                    deleted_at=None,
                )
            )
        if missing_ids:
            await session.execute(
                update(Clip)
                .where(Clip.external_id.in_(missing_ids))
                .values(
                    last_checked_at=checked_at,
                    missing_checks=Clip.missing_checks + 1,
                )
            )
            await session.execute(
                update(Clip)
                .where(
                    Clip.external_id.in_(missing_ids),
                    Clip.missing_checks >= 3,
                    Clip.deleted_at.is_(None),
                )
                .values(deleted_at=checked_at)
            )
        await session.commit()
    return set(missing_ids)


async def purge_deleted_clips(*, older_than_days: int = 30) -> int:
    """Permanently remove clips confirmed absent from Twitch."""
    cutoff = utc_now_naive() - timedelta(days=older_than_days)
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Clip.id).where(
                Clip.deleted_at.is_not(None),
                Clip.deleted_at <= cutoff,
            )
        )
        ids = [int(row[0]) for row in result.all()]
        if not ids:
            return 0
        await session.execute(delete(clip_tags).where(clip_tags.c.clip_id.in_(ids)))
        await session.execute(delete(Clip).where(Clip.id.in_(ids)))
        await session.commit()
        return len(ids)
