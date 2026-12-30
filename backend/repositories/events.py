from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import ChatMessage, Clip, EventVideo, Game, Stream, StreamGame, User, UserProfile
from backend.repositories.media_assets import game_cover_url_expression

# Calendar year in Moscow, stored as naive UTC.
START = datetime(2025, 12, 31, 21)
END = datetime(2026, 12, 31, 21)


async def get_recap(session: AsyncSession, streamer_id: int) -> dict:
    streams, minutes, peak = (await session.execute(
        select(func.count(Stream.id), func.sum(Stream.duration_minutes), func.max(Stream.max_viewers))
        .where(Stream.started_at >= START, Stream.started_at < END)
    )).one()

    messages = (ChatMessage.streamer_id == streamer_id, ChatMessage.deleted_at.is_(None))
    fields = (Stream.id.label("stream_id"), Stream.started_at, Stream.title, Stream.duration_minutes)
    marathons = (await session.execute(
        select(*fields)
        .where(Stream.started_at >= START, Stream.started_at < END, Stream.duration_minutes > 0)
        .order_by(Stream.duration_minutes.desc(), Stream.id).limit(5)
    )).mappings().all()
    rate = func.count() / (Stream.duration_minutes * 60.0)
    loudest = (await session.execute(
        select(*fields, rate.label("messages_per_second"))
        .join(ChatMessage, ChatMessage.stream_id == Stream.id)
        .where(*messages, Stream.started_at >= START, Stream.started_at < END,
               Stream.duration_minutes > 0).group_by(Stream.id)
        .order_by(rate.desc(), Stream.id).limit(5)
    )).mappings().all()

    counts = (
        select(ChatMessage.user_id, func.count().label("value"))
        .where(*messages, ChatMessage.created_at >= START, ChatMessage.created_at < END)
        .group_by(ChatMessage.user_id)
        .subquery()
    )
    leaders = (
        select(counts, func.sum(counts.c.value).over().label("total"))
        .order_by(counts.c.value.desc(), counts.c.user_id).limit(5).subquery()
    )
    current = (
        select(UserProfile.id)
        .where(UserProfile.user_id == leaders.c.user_id, UserProfile.is_current.is_(True))
        .order_by(UserProfile.id.desc()).limit(1).correlate(leaders).scalar_subquery()
    )
    rows = await session.execute(
        select(leaders, User.twitch_user_id.label("twitch_id"), UserProfile.login,
               func.coalesce(UserProfile.display_name, UserProfile.login, "Зритель").label("name"),
               UserProfile.profile_image_url.label("image_url"))
        .select_from(leaders).join(User, User.id == leaders.c.user_id)
        .outerjoin(UserProfile, UserProfile.id == current)
        .order_by(leaders.c.value.desc(), leaders.c.user_id)
    )
    chat = [dict(row) for row in rows.mappings()]

    duration = func.sum(StreamGame.duration_minutes)
    games = await session.execute(
        select(Game.name, duration.label("value"), game_cover_url_expression(Game.id).label("image_url"))
        .select_from(StreamGame).join(Game).join(Stream, Stream.id == StreamGame.stream_id)
        .where(Stream.started_at >= START, Stream.started_at < END,
               func.lower(Game.name).not_in(["just chatting", "общение"]),
               Game.twitch_category_id.is_distinct_from("509658"))
        .group_by(Game.id).having(duration > 0)
        .order_by(duration.desc(), Game.id).limit(5)
    )
    video = await session.scalar(select(EventVideo.youtube_id).where(EventVideo.year == 2026))
    return dict(
        streams=streams, minutes=minutes or 0, peak=peak,
        messages=chat[0]["total"] if chat else 0, chatters=chat,
        games=games.mappings().all(), marathons=marathons, loudest=loudest,
        youtube_id=video,
    )


async def clip_candidates(session: AsyncSession):
    rows = await session.execute(
        select(Clip.external_id, Clip.creator_user_id, Clip.views_count.label("views"))
        .where(Clip.deleted_at.is_(None), Clip.created_at >= START, Clip.created_at < END)
        .order_by(Clip.views_count.desc().nulls_last(), Clip.id)
    )
    return rows.all()


async def save_video(session: AsyncSession, video_id: str | None) -> None:
    if video_id is None:
        await session.execute(delete(EventVideo).where(EventVideo.year == 2026))
    else:
        await session.execute(
            insert(EventVideo).values(year=2026, youtube_id=video_id)
            .on_conflict_do_update(index_elements=[EventVideo.year], set_={"youtube_id": video_id})
        )
    await session.commit()
