"""Read queries for the Twitch media catalog."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

from sqlalchemy import String, and_, cast, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import (
    Clip,
    Game,
    MediaAsset,
    Stream,
    StreamGame,
    StreamRecording,
    StreamRecordingMedia,
    TelegramAnnouncement,
    TelegramAnnouncementMedia,
    TelegramAnnouncementVod,
    User,
    UserProfile,
    clip_tags,
)
from services.media_asset_service import public_asset_url


def _now_utc_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _filter_ids(filters: list[str], prefix: str) -> list[int]:
    ids: list[int] = []
    for item in filters:
        if not item.startswith(prefix):
            continue
        try:
            value = int(item[len(prefix) :])
        except ValueError:
            continue
        if value > 0:
            ids.append(value)
    return list(dict.fromkeys(ids))


def _filter_values(filters: list[str], prefix: str) -> list[str]:
    return list(
        dict.fromkeys(
            item[len(prefix) :].strip().casefold()
            for item in filters
            if item.startswith(prefix) and item[len(prefix) :].strip()
        )
    )


async def _recording_preview_urls(
    session: AsyncSession, recording_ids: list[int]
) -> dict[int, str]:
    if not recording_ids:
        return {}
    priorities = {"manual_preview": 0, "telegram_preview": 1, "twitch_preview": 2}
    selected: dict[int, tuple[int, str]] = {}

    direct_result = await session.execute(
        select(StreamRecordingMedia.recording_id, StreamRecordingMedia.role, MediaAsset)
        .join(MediaAsset, MediaAsset.id == StreamRecordingMedia.asset_id)
        .where(StreamRecordingMedia.recording_id.in_(recording_ids))
    )
    for recording_id, role, asset in direct_result.all():
        url = public_asset_url(asset)
        priority = priorities.get(role)
        if url is not None and priority is not None:
            current = selected.get(int(recording_id))
            if current is None or priority < current[0]:
                selected[int(recording_id)] = (priority, url)

    telegram_result = await session.execute(
        select(StreamRecording.id, MediaAsset)
        .select_from(TelegramAnnouncementVod)
        .join(
            StreamRecording,
            or_(
                TelegramAnnouncementVod.recording_id == StreamRecording.id,
                and_(
                    TelegramAnnouncementVod.recording_id.is_(None),
                    TelegramAnnouncementVod.stream_db_id == StreamRecording.stream_id,
                ),
            ),
        )
        .join(
            TelegramAnnouncementMedia,
            TelegramAnnouncementMedia.announcement_id
            == TelegramAnnouncementVod.announcement_id,
        )
        .join(MediaAsset, MediaAsset.id == TelegramAnnouncementMedia.asset_id)
        .where(
            StreamRecording.id.in_(recording_ids),
            TelegramAnnouncementMedia.role == "photo",
        )
        .order_by(
            TelegramAnnouncementVod.stream_started_at.desc(),
            TelegramAnnouncementMedia.position,
        )
    )
    for recording_id, asset in telegram_result.all():
        url = public_asset_url(asset)
        key = int(recording_id)
        current = selected.get(key)
        if url is not None and (
            current is None or priorities["telegram_preview"] < current[0]
        ):
            selected[key] = (priorities["telegram_preview"], url)
    # While a stream is live, the Telegram VOD job has not necessarily been
    # created yet (it is normally created on stream.offline). Match an
    # unresolved recording to the nearest Telegram announcement in the same
    # stream-start window so its original photo can be displayed immediately.
    # A live recording already has a Twitch preview, but Telegram must still
    # be checked: while the stream is live the Telegram VOD-link job may not
    # exist yet. The time-window fallback is allowed to replace Twitch, never
    # a manual or already-resolved Telegram preview.
    unresolved_ids = [
        recording_id
        for recording_id in recording_ids
        if selected.get(recording_id, (99, ""))[0] > priorities["telegram_preview"]
    ]
    if unresolved_ids:
        live_result = await session.execute(
            select(StreamRecording.id, Stream.started_at, TelegramAnnouncement.posted_at, MediaAsset)
            .join(Stream, Stream.id == StreamRecording.stream_id)
            .join(
                TelegramAnnouncement,
                and_(
                    TelegramAnnouncement.posted_at >= Stream.started_at - timedelta(hours=1),
                    TelegramAnnouncement.posted_at <= Stream.started_at + timedelta(minutes=60),
                ),
            )
            .join(
                TelegramAnnouncementMedia,
                TelegramAnnouncementMedia.announcement_id == TelegramAnnouncement.id,
            )
            .join(MediaAsset, MediaAsset.id == TelegramAnnouncementMedia.asset_id)
            .where(
                StreamRecording.id.in_(unresolved_ids),
                TelegramAnnouncementMedia.role == "photo",
                Stream.started_at.is_not(None),
                TelegramAnnouncement.status != "skipped",
            )
        )
        nearest: dict[int, tuple[timedelta, str]] = {}
        for recording_id, started_at, posted_at, asset in live_result.all():
            url = public_asset_url(asset)
            if url is None or started_at is None or posted_at is None:
                continue
            distance = abs(posted_at - started_at)
            key = int(recording_id)
            current = nearest.get(key)
            if current is None or distance < current[0]:
                nearest[key] = (distance, url)
        for recording_id, (_, url) in nearest.items():
            selected[recording_id] = (priorities["telegram_preview"], url)

    return {recording_id: item[1] for recording_id, item in selected.items()}


async def list_recordings(
    session: AsyncSession,
    *,
    limit: int,
    offset: int,
    search: str | None = None,
    sort: str = "date",
    direction: str = "desc",
    filters: list[str] | None = None,
) -> tuple[list[dict], int, int]:
    selected_filters = filters or []
    conditions = [StreamRecording.is_available.is_(True)]
    if search:
        pattern = f"%{search.strip()}%"
        conditions.append(
            or_(
                StreamRecording.title.ilike(pattern),
                Stream.title.ilike(pattern),
            )
        )
    game_ids = _filter_ids(selected_filters, "game:")
    recording_ids = _filter_ids(selected_filters, "recording:")
    source_filters = _filter_values(selected_filters, "source:")
    source_map = {"twitch": {"twitch", "manual"}, "youtube": {"manual"}, "boosty": {"manual"}}
    if source_filters:
        source_values = set().union(*(source_map.get(value, set()) for value in source_filters))
        if source_values:
            conditions.append(StreamRecording.source.in_(source_values))
        if "twitch" in source_filters:
            conditions.append(
                or_(
                    StreamRecording.source == "twitch",
                    StreamRecording.url.ilike("%twitch.tv%"),
                )
            )
        elif "youtube" in source_filters:
            conditions.append(
                or_(
                    StreamRecording.url.ilike("%youtube.com%"),
                    StreamRecording.url.ilike("%youtu.be%"),
                )
            )
        elif "boosty" in source_filters:
            conditions.append(StreamRecording.url.ilike("%boosty.to%"))
    if game_ids:
        conditions.append(
            select(StreamGame.stream_id)
            .where(
                StreamGame.stream_id == StreamRecording.stream_id,
                StreamGame.game_id.in_(game_ids),
            )
            .exists()
        )
    if recording_ids:
        conditions.append(StreamRecording.id.in_(recording_ids))

    total_all = int(
        (
            await session.execute(
                select(func.count())
                .select_from(StreamRecording)
                .where(
                    StreamRecording.is_available.is_(True),
                )
            )
        ).scalar_one()
        or 0
    )
    total = int(
        (
            await session.execute(
                select(func.count())
                .select_from(StreamRecording)
                .join(Stream, Stream.id == StreamRecording.stream_id)
                .where(*conditions)
            )
        ).scalar_one()
        or 0
    )
    sort_column = {
        "views": StreamRecording.views_count,
        "title": StreamRecording.title,
        "duration": StreamRecording.duration_minutes,
        "date": StreamRecording.recorded_at,
    }.get(sort, StreamRecording.recorded_at)
    order = sort_column.asc() if direction == "asc" else sort_column.desc()
    result = await session.execute(
        select(StreamRecording, Stream.title)
        .join(Stream, Stream.id == StreamRecording.stream_id)
        .where(*conditions)
        .order_by(order.nullslast(), StreamRecording.id.desc())
        .offset(offset)
        .limit(limit)
    )
    rows = result.all()
    if not rows:
        return [], total, total_all

    stream_ids = list({int(recording.stream_id) for recording, _ in rows})
    preview_urls = await _recording_preview_urls(
        session, [int(recording.id) for recording, _ in rows]
    )
    games_result = await session.execute(
        select(StreamGame.stream_id, Game.id, Game.name)
        .join(Game, Game.id == StreamGame.game_id)
        .where(StreamGame.stream_id.in_(stream_ids))
        .order_by(StreamGame.stream_id, StreamGame.started_at)
    )
    games_by_stream: dict[int, list[str]] = {}
    game_refs_by_stream: dict[int, list[dict[str, int | str]]] = {}
    seen_games_by_stream: dict[int, set[int]] = {}
    for stream_id, game_id, game_name in games_result.all():
        stream_key = int(stream_id)
        game_key = int(game_id)
        seen = seen_games_by_stream.setdefault(stream_key, set())
        if game_name and game_key not in seen:
            seen.add(game_key)
            games_by_stream.setdefault(stream_key, []).append(game_name)
            game_refs_by_stream.setdefault(stream_key, []).append(
                {"id": int(game_id), "name": game_name}
            )

    items = [
        {
            "id": int(recording.id),
            "source": recording.source,
            "twitch_video_id": recording.twitch_video_id,
            "title": recording.title or stream_title or "Запись Twitch",
            "url": recording.url,
            "thumbnail_url": preview_urls.get(int(recording.id)) or recording_thumbnail_url(recording.url),
            "recorded_at": recording.recorded_at,
            "duration_minutes": recording.duration_minutes,
            "views_count": recording.views_count,
            "stream_id": int(recording.stream_id),
            "stream_title": stream_title,
            "games": games_by_stream.get(int(recording.stream_id), []),
            "game_refs": game_refs_by_stream.get(int(recording.stream_id), []),
        }
        for recording, stream_title in rows
    ]
    return items, total, total_all


async def list_recording_stream_options(session: AsyncSession) -> list[dict]:
    result = await session.execute(
        select(Stream.id, Stream.title, Stream.started_at)
        .where(Stream.started_at.is_not(None))
        .order_by(Stream.started_at.desc(), Stream.id.desc())
    )
    return [
        {
            "id": int(stream_id),
            "title": title or "Без названия",
            "started_at": started_at,
        }
        for stream_id, title, started_at in result.all()
    ]


def detect_recording_source(url: str) -> str:
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    if host in {"twitch.tv", "m.twitch.tv"} or host.endswith(".twitch.tv"):
        return "manual_twitch"
    if host in {"youtube.com", "youtu.be", "m.youtube.com"} or host.endswith(".youtube.com"):
        return "youtube"
    if host == "boosty.to" or host.endswith(".boosty.to"):
        return "boosty"
    return "manual"


def recording_thumbnail_url(url: str | None) -> str | None:
    if not url:
        return None
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    video_id = None
    if host == "youtu.be":
        video_id = parsed.path.strip("/").split("/")[0]
    elif host.endswith("youtube.com"):
        video_id = parse_qs(parsed.query).get("v", [None])[0]
        if not video_id and parsed.path.startswith("/embed/"):
            video_id = parsed.path.split("/", 2)[2]
    if video_id:
        return f"https://img.youtube.com/vi/{video_id}/hqdefault.jpg"
    return None


async def list_clips(
    session: AsyncSession,
    *,
    limit: int,
    offset: int,
    period: str = "week",
    search: str | None = None,
    sort: str = "views",
    direction: str = "desc",
    filters: list[str] | None = None,
) -> tuple[list[dict], int, int]:
    selected_filters = filters or []
    conditions = [Clip.deleted_at.is_(None)]
    now = _now_utc_naive()
    period_days = {"day": 1, "week": 7, "month": 30}.get(period)
    if period_days is not None:
        conditions.append(Clip.created_at >= now - timedelta(days=period_days))
    game_ids = _filter_ids(selected_filters, "game:")
    creator_ids = _filter_ids(selected_filters, "creator:")
    stream_ids = _filter_ids(selected_filters, "stream:")
    tag_values = _filter_values(selected_filters, "tag:")
    # The menu permits multiple selections of each type (OR within type,
    # AND between game, creator, and stream constraints).
    if game_ids:
        conditions.append(Clip.game_id.in_(game_ids))
    if creator_ids:
        conditions.append(Clip.creator_user_id.in_(creator_ids))
    if stream_ids:
        conditions.append(Clip.stream_id.in_(stream_ids))
    if tag_values:
        conditions.append(
            Clip.id.in_(
                select(clip_tags.c.clip_id).where(
                    clip_tags.c.normalized_tag.in_(tag_values)
                )
            )
        )
    if search:
        pattern = f"%{search.strip()}%"
        conditions.append(
            or_(
                Clip.title.ilike(pattern),
                Stream.title.ilike(pattern),
                Game.name.ilike(pattern),
                UserProfile.display_name.ilike(pattern),
                UserProfile.login.ilike(pattern),
            )
        )

    total_all = int(
        (await session.execute(
            select(func.count()).select_from(Clip).where(Clip.deleted_at.is_(None))
        )).scalar_one()
        or 0
    )
    query = (
        select(Clip)
        .join(Stream, Stream.id == Clip.stream_id)
        .outerjoin(Game, Game.id == Clip.game_id)
        .outerjoin(User, User.id == Clip.creator_user_id)
        .outerjoin(
            UserProfile,
            and_(
                UserProfile.user_id == User.id,
                UserProfile.is_current.is_(True),
            ),
        )
    )
    filtered_query = query.where(*conditions) if conditions else query
    total = int(
        (
            await session.execute(
                select(func.count()).select_from(filtered_query.subquery())
            )
        ).scalar_one()
        or 0
    )
    sort_column = {
        "date": Clip.created_at,
        "title": Clip.title,
        "views": Clip.views_count,
        "duration": Clip.duration_seconds,
    }.get(sort, Clip.views_count)
    order = sort_column.asc() if direction == "asc" else sort_column.desc()
    result = await session.execute(
        select(
            Clip,
            Stream.title.label("stream_title"),
            Game.name.label("game_name"),
            UserProfile.login.label("creator_login"),
            UserProfile.display_name.label("creator_display_name"),
        )
        .join(Stream, Stream.id == Clip.stream_id)
        .outerjoin(Game, Game.id == Clip.game_id)
        .outerjoin(User, User.id == Clip.creator_user_id)
        .outerjoin(
            UserProfile,
            and_(
                UserProfile.user_id == User.id,
                UserProfile.is_current.is_(True),
            ),
        )
        .where(*conditions)
        .order_by(order.nullslast(), Clip.created_at.desc(), Clip.id.desc())
        .offset(offset)
        .limit(limit)
    )
    rows = result.all()
    clip_ids = [int(clip.id) for clip, *_ in rows]
    result = await session.execute(
        select(clip_tags.c.clip_id, clip_tags.c.tag)
        .where(clip_tags.c.clip_id.in_(clip_ids))
        .order_by(clip_tags.c.normalized_tag)
    ) if clip_ids else None
    tags_by_clip: dict[int, list[str]] = {}
    if result is not None:
        for clip_id, tag in result.all():
            tags_by_clip.setdefault(int(clip_id), []).append(str(tag))

    items = [
        {
            "id": int(clip.id),
            "external_id": clip.external_id,
            "title": clip.title,
            "url": clip.url,
            "thumbnail_url": clip.thumbnail_url,
            "created_at": clip.created_at,
            "duration_seconds": clip.duration_seconds,
            "views_count": clip.views_count,
            "stream_id": int(clip.stream_id),
            "stream_title": stream_title,
            "game_id": int(clip.game_id) if clip.game_id is not None else None,
            "game_name": game_name,
            "creator_user_id": (
                int(clip.creator_user_id)
                if clip.creator_user_id is not None
                else None
            ),
            "creator_login": creator_login,
            "creator_display_name": creator_display_name,
            "tags": tags_by_clip.get(int(clip.id), []),
        }
        for clip, stream_title, game_name, creator_login, creator_display_name
        in rows
    ]
    return items, total, total_all


async def list_filter_options(
    session: AsyncSession, *, section: str
) -> dict[str, list[dict[str, str]]]:
    """Available game and (for clips) creator filters."""
    games_query = (
        select(Game.id, Game.name)
        .join(StreamGame, StreamGame.game_id == Game.id)
        .join(StreamRecording, StreamRecording.stream_id == StreamGame.stream_id)
        .where(StreamRecording.is_available.is_(True))
        .distinct()
        .order_by(Game.name)
        if section == "recordings"
        else select(Game.id, Game.name)
        .join(Clip, Clip.game_id == Game.id)
        .where(Clip.deleted_at.is_(None))
        .distinct()
        .order_by(Game.name)
    )
    games_result = await session.execute(games_query)
    games = [
        {"key": f"game:{int(game_id)}", "label": f"Игра: {game_name}"}
        for game_id, game_name in games_result.all()
        if game_name
    ]

    creators: list[dict[str, str]] = []
    streams: list[dict[str, str]] = []
    if section == "clips":
        creator_label = func.coalesce(
            UserProfile.display_name,
            UserProfile.login,
            cast(User.id, String),
        )
        creators_result = await session.execute(
            select(User.id, creator_label)
            .join(Clip, Clip.creator_user_id == User.id)
            .where(Clip.deleted_at.is_(None))
            .outerjoin(
                UserProfile,
                and_(
                    UserProfile.user_id == User.id,
                    UserProfile.is_current.is_(True),
                ),
            )
            .distinct()
            .order_by(creator_label)
        )
        creators = [
            {"key": f"creator:{int(user_id)}", "label": f"Автор: {display_name}"}
            for user_id, display_name in creators_result.all()
            if display_name
        ]
        streams_result = await session.execute(
            select(Stream.id, Stream.started_at, Stream.title)
            .join(Clip, Clip.stream_id == Stream.id)
            .where(Clip.deleted_at.is_(None))
            .distinct()
            .order_by(Stream.started_at.desc())
        )
        streams = [
            {
                "key": f"stream:{int(stream_id)}",
                "label": (
                    f"Стрим: {started_at:%d.%m.%Y} — {title or 'без названия'}"
                    if started_at is not None
                    else f"Стрим: {title or 'без названия'}"
                ),
            }
            for stream_id, started_at, title in streams_result.all()
        ]
    return {"games": games, "creators": creators, "streams": streams}


async def list_clip_tag_options(session: AsyncSession) -> list[dict[str, str]]:
    result = await session.execute(
        select(clip_tags.c.tag, clip_tags.c.normalized_tag)
        .join(Clip, Clip.id == clip_tags.c.clip_id)
        .where(Clip.deleted_at.is_(None))
        .distinct()
        .order_by(clip_tags.c.normalized_tag)
    )
    return [
        {"key": f"tag:{normalized_tag}", "label": f"Тег: {tag}"}
        for tag, normalized_tag in result.all()
    ]


async def get_clip_tags(session: AsyncSession, clip_id: int) -> dict | None:
    clip = await session.get(Clip, clip_id)
    if clip is None:
        return None
    result = await session.execute(
        select(clip_tags.c.tag)
        .where(clip_tags.c.clip_id == clip_id)
        .order_by(clip_tags.c.normalized_tag)
    )
    return {"clip_id": int(clip_id), "tags": list(result.scalars().all())}


async def update_clip_tags(
    session: AsyncSession, clip_id: int, tags: list[str]
) -> dict | None:
    clip = await session.get(Clip, clip_id)
    if clip is None:
        return None
    normalized_items: list[tuple[str, str]] = []
    seen: set[str] = set()
    for value in tags:
        tag = " ".join(str(value).split()).strip()
        normalized = tag.casefold()
        if not tag or normalized in seen:
            continue
        seen.add(normalized)
        normalized_items.append((tag, normalized))
    await session.execute(delete(clip_tags).where(clip_tags.c.clip_id == clip_id))
    if normalized_items:
        await session.execute(
            clip_tags.insert(),
            [
                {"clip_id": clip_id, "tag": tag, "normalized_tag": normalized}
                for tag, normalized in normalized_items
            ],
        )
    return await get_clip_tags(session, clip_id)
