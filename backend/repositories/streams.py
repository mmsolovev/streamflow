"""Streams query layer — mirrors sheets_streams.py without Google Sheets."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from services import stream_tags as tag_rules
from utils.time_utils import utc_now_naive
from database.models import (
    Tag,
    Stream,
    StreamGame,
    StreamRecording,
    StreamRuntimeSample,
    StreamRuntimeSession,
    User,
    UserProfile,
    stream_tag_overrides,
    stream_tags,
    streamers_on_stream,
)
from backend.repositories.filters import stream_participant_condition, stream_tag_condition
from backend.repositories.list_query import ListQuery
from config import settings as bot_settings

_TWITCH_MENTION_RE = re.compile(r"(?<![A-Za-z0-9_])@([A-Za-z0-9_]{1,25})\b")


def extract_twitch_mentions(title: str | None) -> list[str]:
    """Извлечь уникальные Twitch-логины вида `@login` из названия эфира."""
    if not title:
        return []
    mentions: list[str] = []
    seen: set[str] = set()
    for match in _TWITCH_MENTION_RE.finditer(title):
        login = match.group(1)
        normalized = login.casefold()
        if normalized not in seen:
            seen.add(normalized)
            mentions.append(login)
    return mentions


def _not_collecting_stream():
    return ~select(StreamRuntimeSession.id).where(
        StreamRuntimeSession.stream_id == Stream.id,
        StreamRuntimeSession.status == "collecting",
    ).exists()


async def list_streams_filter_options(session: AsyncSession) -> dict:
    """Доступные значения фильтров стримов: теги, даты и участники.

    Теги стримов собираются в Python (жанры игр + особые значения), поэтому
    значения считаются одним проходом по данным.
    """
    q = (
        select(Stream)
        .options(selectinload(Stream.stream_games).selectinload(StreamGame.game))
        .where(_not_collecting_stream())
    )
    streams = (await session.execute(q)).scalars().unique().all()
    stream_ids = [stream.id for stream in streams]
    tags_by_stream = await _stream_tags_map(session, stream_ids)
    participants = await _participants_map(session, stream_ids)

    values: set[str] = set()
    participants_by_login: dict[str, dict[str, str]] = {}
    for stream in streams:
        values.update(tags_by_stream.get(stream.id, []))
        stream_participants = participants.get(stream.id, [])
        for participant in stream_participants:
            login = (participant.get("login") or "").strip().lower()
            if not login:
                continue
            label = participant.get("display_name") or participant.get("login") or login
            participants_by_login.setdefault(
                login,
                {"login": login, "label": label},
            )

    return {
        "tags": sorted(values, key=lambda value: value.lower()),
        "dates": sorted(
            {
                stream.started_at.date().isoformat()
                for stream in streams
                if stream.started_at
            },
            reverse=True,
        ),
        "participants": sorted(
            participants_by_login.values(),
            key=lambda entry: entry["label"].lower(),
        ),
    }


async def list_streams(
    session: AsyncSession,
    *,
    limit: int,
    offset: int,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    stream_id: int | None = None,
    query: ListQuery | None = None,
) -> tuple[list[dict], int, int, dict[str, int]]:
    """Список стримов: поиск, фильтры, сортировка и пагинация выполняются в БД."""
    query = query or ListQuery()
    # Runtime создаёт строку `streams` в момент старта эфира. Пока сессия
    # collecting, её показываем отдельным live-островком, а не как историю.
    where = [_not_collecting_stream()]
    if stream_id is not None:
        where.append(Stream.id == stream_id)
    if date_from is not None:
        where.append(Stream.started_at >= date_from)
    if date_to is not None:
        where.append(Stream.started_at < date_to + timedelta(days=1))

    search_condition = query.text_condition((Stream.title,))
    if search_condition is not None:
        where.append(search_condition)
    if query.has("vod"):
        where.append(
            select(StreamRecording.stream_id)
            .where(
                StreamRecording.stream_id == Stream.id,
                StreamRecording.source == "twitch",
                StreamRecording.is_available.is_(True),
            )
            .exists()
        )
    if query.has("participants"):
        where.append(
            select(streamers_on_stream.c.stream_id)
            .where(streamers_on_stream.c.stream_id == Stream.id)
            .exists()
        )
    tag_cond = stream_tag_condition(Stream.id, query.tags)
    if tag_cond is not None:
        where.append(tag_cond)
    participant_cond = stream_participant_condition(Stream.id, query.participants)
    if participant_cond is not None:
        where.append(participant_cond)

    total_all = int(
        (
            await session.execute(
                select(func.count()).select_from(Stream).where(_not_collecting_stream())
            )
        ).scalar_one()
        or 0
    )
    total = int(
        (
            await session.execute(
                select(func.count()).select_from(Stream).where(*where)
            )
        ).scalar_one()
        or 0
    )

    # Количество игр на стриме — для сортировки по столбцу «Игры».
    games_count = (
        select(func.count())
        .select_from(StreamGame)
        .where(StreamGame.stream_id == Stream.id)
        .scalar_subquery()
    )
    participants_count = (
        select(func.count())
        .select_from(streamers_on_stream)
        .where(streamers_on_stream.c.stream_id == Stream.id)
        .scalar_subquery()
    )
    sort_column = {
        "date": Stream.started_at,
        "title": Stream.title,
        "games": games_count,
        "duration": Stream.duration_minutes,
        "participants": participants_count,
    }.get(query.sort or "", Stream.started_at)

    q = (
        select(Stream)
        .options(selectinload(Stream.stream_games).selectinload(StreamGame.game))
        .where(*where)
        .order_by(
            sort_column.asc() if not query.is_desc else sort_column.desc(),
            Stream.id.desc(),
        )
        .offset(offset)
        .limit(limit)
    )
    streams = (await session.execute(q)).scalars().unique().all()
    if not streams:
        return [], total, total_all, {"total": total_all, "with_vod": 0}

    stream_ids = [stream.id for stream in streams]

    participants = await _participants_map(session, stream_ids)
    tags_by_stream = await _stream_tags_map(session, stream_ids)
    vod_by_stream = await _vods_map(session, stream_ids)

    items = []
    for stream in streams:
        games = [sg.game for sg in stream.stream_games if sg.game]
        user_names = participants.get(stream.id, [])
        tags = tags_by_stream.get(stream.id, [])

        vod_urls = vod_by_stream.get(stream.id, [])
        items.append({
            "id": stream.id,
            "started_at": stream.started_at,
            "ended_at": stream.ended_at,
            "duration_minutes": stream.duration_minutes,
            "title": stream.title or "",
            "games": [game.name for game in games],
            "tags": tags,
            "participants": user_names,
            "vod_url": vod_urls[0] if vod_urls else None,
            "vod_urls": vod_urls,
            "avg_viewers": stream.avg_viewers,
            "max_viewers": stream.max_viewers,
        })

    with_vod = int(
        (
            await session.execute(
                select(func.count())
                .select_from(Stream)
                .where(
                    select(StreamRecording.stream_id)
                    .where(
                        StreamRecording.stream_id == Stream.id,
                        StreamRecording.source == "twitch",
                        StreamRecording.is_available.is_(True),
                    )
                    .exists()
                )
            )
        ).scalar_one()
        or 0
    )
    total_minutes = int(
        (
            await session.execute(
                select(func.coalesce(func.sum(Stream.duration_minutes), 0))
            )
        ).scalar_one()
        or 0
    )
    return items, total, total_all, {
        "total": total_all,
        "with_vod": with_vod,
        "total_minutes": total_minutes,
    }


async def get_current_stream(session: AsyncSession) -> dict | None:
    """Текущий эфир из свежей runtime-сессии; без отдельного хранения состояния."""
    result = await session.execute(
        select(StreamRuntimeSession, Stream)
        .join(Stream, Stream.id == StreamRuntimeSession.stream_id)
        .where(StreamRuntimeSession.status == "collecting")
        .order_by(StreamRuntimeSession.started_at.desc())
        .limit(1)
    )
    row = result.first()
    if row is None:
        return None

    runtime_session, stream = row
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    heartbeat = (
        runtime_session.last_sample_at
        or runtime_session.updated_at
        or runtime_session.created_at
        or runtime_session.started_at
    )
    freshness_seconds = max(
        180,
        int(bot_settings.STREAM_RUNTIME_SAMPLE_SECONDS) * 3,
    )
    if (
        heartbeat is None
        or (now - heartbeat).total_seconds() > freshness_seconds
        or (heartbeat - now).total_seconds() > 30
    ):
        return None

    samples_result = await session.execute(
        select(
            StreamRuntimeSample.sampled_at,
            StreamRuntimeSample.title,
            StreamRuntimeSample.category_name,
            StreamRuntimeSample.category_id,
        )
        .where(
            StreamRuntimeSample.stream_id == runtime_session.stream_id,
            StreamRuntimeSample.stream_session_id == runtime_session.id,
        )
        .order_by(StreamRuntimeSample.sampled_at)
    )

    title = stream.title or ""
    games: list[str] = []
    seen_games: set[str] = set()
    for sample in samples_result.all():
        sampled_at, sample_title, category_name, category_id = sample
        if sample_title:
            title = sample_title
        if not category_name:
            continue
        key = str(category_id or category_name).casefold()
        if key not in seen_games:
            seen_games.add(key)
            games.append(category_name)

    channel_login = (
        bot_settings.TWITCH_PRIMARY_CHANNEL
        or bot_settings.RECOMMENDATIONS_STREAMER_LOGIN
        or "tabula"
    ).strip().lstrip("@").casefold()
    started_at = runtime_session.started_at
    duration_minutes = max(0, int((now - started_at).total_seconds() // 60))
    mentioned_logins = extract_twitch_mentions(title)
    mentioned_display_names: dict[str, str] = {}
    if mentioned_logins:
        participants = (await _participants_map(session, [stream.id])).get(stream.id, [])
        logins = {login.casefold() for login in mentioned_logins}
        for participant in participants:
            login = (participant["login"] or "").casefold()
            name = participant["display_name"]
            if login in logins and name and not name.startswith("@"):
                mentioned_display_names[login] = name

    return {
        "id": int(stream.id),
        "started_at": started_at,
        "title": title,
        "games": games,
        "duration_minutes": duration_minutes,
        "channel_url": f"https://www.twitch.tv/{channel_login}",
        "mentioned_logins": mentioned_logins,
        "mentioned_display_names": mentioned_display_names,
        "last_sample_at": runtime_session.last_sample_at,
    }


async def get_stream(session: AsyncSession, stream_id: int) -> dict | None:
    result = await session.execute(
        select(Stream)
        .options(selectinload(Stream.stream_games).selectinload(StreamGame.game))
        .where(Stream.id == stream_id)
    )
    stream = result.scalar_one_or_none()
    if not stream:
        return None

    participants = await _participants_map(session, [stream_id])
    tags_by_stream = await _stream_tags_map(session, [stream_id])
    vod_by_stream = await _vods_map(session, [stream_id])

    games = [sg.game for sg in stream.stream_games if sg.game]
    user_names = participants.get(stream.id, [])
    tags = tags_by_stream.get(stream.id, [])

    vod_urls = vod_by_stream.get(stream.id, [])
    return {
        "id": stream.id,
        "started_at": stream.started_at,
        "ended_at": stream.ended_at,
        "duration_minutes": stream.duration_minutes,
        "title": stream.title or "",
        "games": [game.name for game in games],
        "tags": tags,
        "participants": user_names,
        "vod_url": vod_urls[0] if vod_urls else None,
        "vod_urls": vod_urls,
        "avg_viewers": stream.avg_viewers,
        "max_viewers": stream.max_viewers,
    }


async def get_stream_tags(session: AsyncSession, stream_id: int) -> dict | None:
    stream = await session.get(Stream, stream_id)
    if stream is None:
        return None
    result = await session.execute(
        select(Tag.name)
        .join(stream_tags, stream_tags.c.tag_id == Tag.id)
        .where(
            stream_tags.c.stream_id == stream_id,
            Tag.tag_type.in_(["genre", "stream"]),
        )
        .order_by(func.lower(Tag.name))
    )
    rules = await session.execute(
        select(Tag.name, stream_tag_overrides.c.decision)
        .join(stream_tag_overrides, stream_tag_overrides.c.tag_id == Tag.id)
        .where(stream_tag_overrides.c.stream_id == stream_id, Tag.tag_type.in_(["genre", "stream"]))
        .order_by(func.lower(Tag.name))
    )
    return {
        "stream_id": stream.id,
        "stream_title": stream.title or "",
        "overrides": [{"name": name, "decision": decision} for name, decision in rules],
        "tags": list(result.scalars().all()),
    }


class StreamTagsChanged(Exception):
    """The editor opened an older version of this stream."""


async def update_stream_tags(
    session: AsyncSession, stream_id: int, tags: list[str], *,
    expected_tags: list[str] | None = None, reset_tags: list[str] | None = None,
) -> dict | None:
    stream = await tag_rules.lock_stream(session, stream_id)
    if stream is None:
        return None
    if expected_tags is not None:
        view = await get_stream_tags(session, stream_id)
        if set(expected_tags) != set(view["tags"]):
            raise StreamTagsChanged

    names = {}
    for value in tags:
        if name := value.strip():
            names.setdefault(name.casefold(), name)
    reset = {value.strip().casefold() for value in reset_tags or []}
    # Names are the public API. Preserve matching IDs even if two taxonomies overlap.
    # PostgreSQL lower() under the C locale does not fold Cyrillic.
    rows = await session.execute(
        select(Tag.id, Tag.name).where(Tag.tag_type.in_(["genre", "stream"])).order_by(Tag.id)
    )
    known: dict[str, list[int]] = {}
    for key, name in rows:
        known.setdefault(name.casefold(), []).append(key)

    current = await tag_rules.visible_ids(session, stream_id)
    requested = set()
    for key, name in sorted(names.items()):
        if key in known:
            requested.update(current.intersection(known[key]) or [known[key][0]])
        elif key not in reset:
            statement = insert(Tag).values(name=name, tag_type="stream", created_at=utc_now_naive())
            tag_id = await session.scalar(statement.on_conflict_do_nothing().returning(Tag.id))
            if tag_id is None:
                tag_id = await session.scalar(select(Tag.id).filter_by(name=name, tag_type="stream"))
            requested.add(tag_id)
    await tag_rules.reconcile(
        session, stream, requested=requested,
        reset={tag_id for key in reset for tag_id in known.get(key, [])},
    )
    return await get_stream_tags(session, stream_id)


async def _participants_map(session: AsyncSession, stream_ids: list[int]) -> dict[int, list[dict]]:
    if not stream_ids:
        return {}
    result = await session.execute(
        select(
            streamers_on_stream.c.stream_id,
            User.id,
            UserProfile.login,
            UserProfile.display_name,
            UserProfile.twitch_url,
        )
        .join(User, User.id == streamers_on_stream.c.streamer_id)
        .join(UserProfile, UserProfile.user_id == User.id)
        .where(
            streamers_on_stream.c.stream_id.in_(stream_ids),
            UserProfile.is_current.is_(True),
        )
        .order_by(func.lower(UserProfile.display_name).asc())
    )
    mapping: dict[int, list[dict]] = {}
    for stream_id, user_id, login, display_name, twitch_url in result.all():
        mapping.setdefault(stream_id, []).append(
            {
                "user_id": user_id,
                "login": login,
                "display_name": display_name or login,
                "twitch_url": twitch_url,
            }
        )
    return mapping


async def _stream_tags_map(session: AsyncSession, stream_ids: list[int]) -> dict[int, list[str]]:
    if not stream_ids:
        return {}
    result = await session.execute(
        select(stream_tags.c.stream_id, Tag.abbreviation, Tag.name)
        .join(Tag, Tag.id == stream_tags.c.tag_id)
        .where(
            stream_tags.c.stream_id.in_(stream_ids),
            Tag.tag_type.in_(["genre", "stream"]),
        )
        .order_by(stream_tags.c.stream_id, func.lower(Tag.name))
    )
    mapping: dict[int, list[str]] = {}
    for stream_id, abbreviation, name in result.all():
        genre = abbreviation or name
        if not genre:
            continue
        mapping.setdefault(stream_id, []).append(genre)
    return mapping


async def _vods_map(session: AsyncSession, stream_ids: list[int]) -> dict[int, list[str]]:
    """Все записи стримов по источникам Twitch, в порядке добавления."""
    if not stream_ids:
        return {}
    result = await session.execute(
        select(StreamRecording.stream_id, StreamRecording.url)
        .where(
            StreamRecording.stream_id.in_(stream_ids),
            StreamRecording.source == "twitch",
            StreamRecording.is_available.is_(True),
        )
        .order_by(StreamRecording.id.asc())
    )
    mapping: dict[int, list[str]] = {}
    for stream_id, url in result.all():
        urls = mapping.setdefault(stream_id, [])
        if url and url not in urls:
            urls.append(url)
    return mapping

async def add_stream_participant(
    session: AsyncSession, stream_id: int, user_login: str
) -> dict | None:
    """Добавляет участника на стрим по логину. None — стрим или пользователь не найден."""
    stream = await tag_rules.lock_stream(session, stream_id)
    if stream is None:
        return None

    row = (
        await session.execute(
            select(
                User.id,
                UserProfile.login,
                UserProfile.display_name,
                UserProfile.twitch_url,
            )
            .join(UserProfile, UserProfile.user_id == User.id)
            .where(
                UserProfile.is_current.is_(True),
                func.lower(UserProfile.login) == user_login.strip().casefold(),
            )
            .limit(1)
        )
    ).first()
    if row is None:
        return None

    user_id, login, display_name, twitch_url = row
    exists = (
        await session.execute(
            select(streamers_on_stream.c.stream_id).where(
                streamers_on_stream.c.stream_id == stream_id,
                streamers_on_stream.c.streamer_id == user_id,
            )
        )
    ).first()
    if exists is None:
        await session.execute(
            streamers_on_stream.insert().values(
                stream_id=stream_id,
                streamer_id=user_id,
                role="guest",
                created_at=utc_now_naive(),
            )
        )
    await tag_rules.reconcile(session, stream)
    await session.commit()

    return {
        "user_id": user_id,
        "login": login,
        "display_name": display_name or login,
        "twitch_url": twitch_url,
    }


async def remove_stream_participant(
    session: AsyncSession, stream_id: int, user_id: int
) -> bool:
    """Удаляет участника со стрима. False — такой связи не было."""
    stream = await tag_rules.lock_stream(session, stream_id)
    if stream is None:
        return False
    result = await session.execute(
        streamers_on_stream.delete().where(
            streamers_on_stream.c.stream_id == stream_id,
            streamers_on_stream.c.streamer_id == user_id,
        )
    )
    if result.rowcount:
        await tag_rules.reconcile(session, stream)
    await session.commit()
    return bool(result.rowcount)
