"""Games query layer — mirrors sheets_games.py without Google Sheets."""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone

from sqlalchemy import and_, func, literal, or_, select, true
from sqlalchemy.dialects.postgresql import aggregate_order_by, insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from utils.time_utils import utc_now_naive
from database.models import (
    Game,
    GameMetadataHLTB,
    GameMetadataIGDB,
    GameStats,
    GameTwitchCategory,
    Tag,
    Stream,
    StreamGame,
    StreamRecording,
    StreamRuntimeSample,
    StreamRuntimeSession,
    StreamStatsJob,
    User,
    UserProfile,
    game_tags as game_tag_links,
    game_recommendations,
    streamer_games,
)
from backend.repositories._shared import game_recommenders, release_delta_days
from backend.repositories.filters import tag_condition
from backend.repositories.list_query import ListQuery
from backend.repositories.media_assets import game_cover_url_expression
from backend.repositories.releases import RECENT_RELEASE_DAYS
from config import settings as bot_settings
from pipeline.load.load_recommendations import UPCOMING_RELEASE_LOGIN
from services.media_asset_service import get_game_cover_url

_LIGHT_PLATFORMS = {"PC (Microsoft Windows)", "PlayStation 4", "PlayStation 5"}

#: Сколько стримов по игре отдаём сразу на странице игры (остальные — по кнопке).
GAME_STREAMS_PREVIEW = 50


def _runtime_game_durations(
    samples: list[tuple],
    *,
    started_at: datetime,
    ended_at: datetime,
) -> list[dict]:
    """Сложить интервалы по Twitch-категориям, включая повторные заходы в игру."""
    durations: dict[str, dict] = {}
    current_key: str | None = None
    current_start: datetime | None = None
    current_game: dict | None = None
    sample_interval = timedelta(
        seconds=max(int(bot_settings.STREAM_RUNTIME_SAMPLE_SECONDS), 1)
    )

    def add_duration(key: str | None, game: dict | None, start, end) -> None:
        if key is None or game is None or start is None or end <= start:
            return
        entry = durations.setdefault(
            key,
            {
                **game,
                "duration_seconds": 0.0,
            },
        )
        entry["duration_seconds"] += (end - start).total_seconds()
        # Twitch может переименовать категорию с тем же ID — покажем последнее имя.
        entry["category_name"] = game["category_name"]

    for sampled_at, category_name, category_id in samples:
        if not category_name:
            continue
        normalized_id = str(category_id or "").strip() or None
        key = (
            f"id:{normalized_id}"
            if normalized_id
            else f"name:{category_name.casefold()}"
        )
        game = {
            "category_id": normalized_id,
            "category_name": category_name,
            "first_played_at": sampled_at,
        }
        if current_key is None:
            # Первый sample обычно записывается сразу при старте; ограничиваем
            # начальный интервал одним периодом, если коллектор запоздал.
            current_key = key
            current_game = game
            current_start = max(started_at, sampled_at - sample_interval)
        elif key != current_key:
            add_duration(current_key, current_game, current_start, sampled_at)
            current_key = key
            current_game = game
            current_start = sampled_at
        else:
            current_game = game

    add_duration(current_key, current_game, current_start, ended_at)

    result = []
    for key, game in durations.items():
        seconds = game["duration_seconds"]
        result.append(
            {
                "key": key,
                "category_id": game["category_id"],
                "category_name": game["category_name"],
                "first_played_at": game["first_played_at"],
                "duration_minutes": int((seconds + 30) // 60),
            }
        )
    return result


async def list_current_stream_games(session: AsyncSession) -> list[dict]:
    """Игры активного стрима и завершённых сессий до конца runtime-агрегации."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    result = await session.execute(
        select(StreamRuntimeSession, Stream, StreamStatsJob)
        .join(Stream, Stream.id == StreamRuntimeSession.stream_id)
        .outerjoin(
            StreamStatsJob,
            StreamStatsJob.stream_session_id == StreamRuntimeSession.id,
        )
        .where(
            or_(
                StreamRuntimeSession.status == "collecting",
                StreamStatsJob.status.in_(("pending", "processing", "failed")),
            )
        )
        .order_by(StreamRuntimeSession.started_at.desc())
    )
    sessions = result.all()
    if not sessions:
        return []

    eligible = []
    freshness_seconds = max(
        180,
        int(bot_settings.STREAM_RUNTIME_SAMPLE_SECONDS) * 3,
    )
    for runtime_session, stream, job in sessions:
        is_live = runtime_session.status == "collecting"
        if is_live:
            heartbeat = (
                runtime_session.last_sample_at
                or runtime_session.updated_at
                or runtime_session.created_at
                or runtime_session.started_at
            )
            if (
                heartbeat is None
                or (now - heartbeat).total_seconds() > freshness_seconds
                or (heartbeat - now).total_seconds() > 30
            ):
                continue
            ended_at = now
        else:
            # Сюда попадают только сессии с незавершённой задачей агрегации.
            ended_at = runtime_session.ended_at or stream.ended_at
            if ended_at is None:
                continue
        eligible.append((runtime_session, stream, is_live, ended_at))

    if not eligible:
        return []

    session_ids = [int(row[0].id) for row in eligible]
    sample_result = await session.execute(
        select(
            StreamRuntimeSample.stream_session_id,
            StreamRuntimeSample.sampled_at,
            StreamRuntimeSample.category_name,
            StreamRuntimeSample.category_id,
        )
        .where(StreamRuntimeSample.stream_session_id.in_(session_ids))
        .order_by(
            StreamRuntimeSample.stream_session_id,
            StreamRuntimeSample.sampled_at,
        )
    )
    samples_by_session: dict[int, list[tuple]] = {session_id: [] for session_id in session_ids}
    for session_id, sampled_at, category_name, category_id in sample_result.all():
        samples_by_session.setdefault(int(session_id), []).append(
            (sampled_at, category_name, category_id)
        )

    duration_groups: list[tuple[object, object, bool, datetime, list[dict]]] = []
    for runtime_session, stream, is_live, ended_at in eligible:
        games = _runtime_game_durations(
            samples_by_session.get(int(runtime_session.id), []),
            started_at=runtime_session.started_at,
            ended_at=ended_at,
        )
        if games:
            duration_groups.append(
                (runtime_session, stream, is_live, ended_at, games)
            )

    if not duration_groups:
        return []

    category_ids = {
        game["category_id"]
        for _, _, _, _, games in duration_groups
        for game in games
        if game["category_id"]
    }
    category_names = {
        game["category_name"].casefold()
        for _, _, _, _, games in duration_groups
        for game in games
    }
    game_metadata_by_category: dict[str, dict] = {}
    game_metadata_by_name: dict[str, dict] = {}

    if category_ids:
        mapped_rows = await session.execute(
            select(
                GameTwitchCategory.twitch_category_id,
                Game.id,
                Game.name,
                GameMetadataIGDB.steam_url,
                game_cover_url_expression(Game.id),
            )
            .join(Game, Game.id == GameTwitchCategory.game_id)
            .outerjoin(GameMetadataIGDB, GameMetadataIGDB.game_id == Game.id)
            .where(GameTwitchCategory.twitch_category_id.in_(category_ids))
        )
        for category_id, game_id, name, steam_url, cover_url in mapped_rows.all():
            game_metadata_by_category[str(category_id)] = {
                "game_id": int(game_id),
                "name": name,
                "steam_url": steam_url,
                "cover_url": cover_url,
            }

    missing_ids = category_ids - set(game_metadata_by_category)
    fallback_conditions = []
    if missing_ids:
        fallback_conditions.append(Game.twitch_category_id.in_(missing_ids))
    if category_names:
        fallback_conditions.append(func.lower(Game.name).in_(category_names))
    if fallback_conditions:
        fallback_rows = await session.execute(
            select(
                Game.id,
                Game.name,
                Game.twitch_category_id,
                GameMetadataIGDB.steam_url,
                game_cover_url_expression(Game.id),
            )
            .outerjoin(GameMetadataIGDB, GameMetadataIGDB.game_id == Game.id)
            .where(or_(*fallback_conditions))
        )
        for game_id, name, twitch_category_id, steam_url, cover_url in fallback_rows.all():
            metadata = {
                "game_id": int(game_id),
                "name": name,
                "steam_url": steam_url,
                "cover_url": cover_url,
            }
            if twitch_category_id:
                game_metadata_by_category.setdefault(str(twitch_category_id), metadata)
            game_metadata_by_name.setdefault(name.casefold(), metadata)

    items_by_game: dict[str, dict] = {}
    for runtime_session, stream, is_live, ended_at, games in duration_groups:
        for game in games:
            metadata = (
                game_metadata_by_category.get(game["category_id"])
                if game["category_id"]
                else None
            ) or game_metadata_by_name.get(game["category_name"].casefold())
            game_id = metadata["game_id"] if metadata else None
            name = metadata["name"] if metadata else game["category_name"]
            key = (
                f"game:{game_id}"
                if game_id is not None
                else f"name:{name.casefold()}"
            )
            item = items_by_game.get(key)
            if item is None:
                items_by_game[key] = {
                    "key": key,
                    "stream_id": int(stream.id),
                    "game_id": game_id,
                    "name": name,
                    "duration_minutes": game["duration_minutes"],
                    "steam_url": metadata["steam_url"] if metadata else None,
                    "cover_url": metadata["cover_url"] if metadata else None,
                    "is_live": is_live,
                    "started_at": runtime_session.started_at,
                    "first_played_at": game["first_played_at"],
                    "ended_at": None if is_live else ended_at,
                }
                continue

            item["duration_minutes"] += game["duration_minutes"]
            if runtime_session.started_at > item["started_at"]:
                item.update(
                    stream_id=int(stream.id),
                    started_at=runtime_session.started_at,
                    first_played_at=game["first_played_at"],
                    ended_at=None if is_live else ended_at,
                )
            item["is_live"] = item["is_live"] or is_live
            if item["is_live"]:
                item["ended_at"] = None

    return sorted(
        items_by_game.values(),
        key=lambda item: item["first_played_at"],
        reverse=True,
    )


async def _game_streams(
    session: AsyncSession, game_id: int, *, limit: int | None = None, offset: int = 0
) -> tuple[list[dict], int]:
    """Стримы, на которых играли в игру (от новейших к самым старым)."""
    count_q = select(func.count()).select_from(StreamGame).where(
        StreamGame.game_id == game_id
    )
    total = int((await session.execute(count_q)).scalar_one() or 0)

    q = (
        select(
            Stream.id,
            Stream.started_at,
            Stream.duration_minutes,
            Stream.title,
        )
        .join(StreamGame, StreamGame.stream_id == Stream.id)
        .where(StreamGame.game_id == game_id)
        .order_by(Stream.started_at.desc(), Stream.id.desc())
        .offset(offset)
    )
    if limit is not None:
        q = q.limit(limit)
    rows = (await session.execute(q)).all()
    if not rows:
        return [], total

    vods = (
        await session.execute(
            select(StreamRecording.stream_id, StreamRecording.url)
            .where(
                StreamRecording.stream_id.in_([row[0] for row in rows]),
                StreamRecording.source == "twitch",
                StreamRecording.is_available.is_(True),
            )
            .order_by(StreamRecording.id.asc())
        )
    ).all()
    vod_map: dict[int, str] = {}
    for stream_id, url in vods:
        vod_map.setdefault(stream_id, url)

    return (
        [
            {
                "id": row[0],
                "started_at": row[1],
                "duration_minutes": row[2],
                "title": row[3] or "",
                "vod_url": vod_map.get(row[0]),
            }
            for row in rows
        ],
        total,
    )


async def _user_recommendations_count(session: AsyncSession, game_id: int) -> int:
    """Число рекомендаций без псевдопользователя Twitch (как в листе «Советы»)."""
    twitch_ids = (
        select(User.id)
        .join(UserProfile, UserProfile.user_id == User.id)
        .where(
            UserProfile.login == UPCOMING_RELEASE_LOGIN,
            UserProfile.is_current.is_(True),
        )
        .scalar_subquery()
    )
    result = await session.execute(
        select(func.count())
        .select_from(game_recommendations)
        .where(
            game_recommendations.c.game_id == game_id,
            game_recommendations.c.user_id.notin_(twitch_ids),
        )
    )
    return int(result.scalar_one() or 0)


def _sheets_presence(
    *,
    has_streams: bool,
    has_recommendations: bool,
    has_user_recommendations: bool,
    release_date,
) -> tuple[bool, bool, bool]:
    """В каких листах «Статистики» присутствует игра.

    Условия те же, что и у соответствующих списков:

    * «Игры» — игра была на стримах;
    * «Релизы» — есть рекомендация, а релиз ещё не прошёл (или вышел недавно,
      в пределах `RECENT_RELEASE_DAYS`), либо дата релиза неизвестна;
    * «Советы» — есть рекомендация (без псевдопользователя Twitch), а релиз
      уже состоялся.
    """
    now = utc_now_naive()
    recent_cutoff = datetime.combine(
        now.date() - timedelta(days=RECENT_RELEASE_DAYS - 1), time.min
    )
    in_games = has_streams
    in_releases = has_recommendations and (
        release_date is None or release_date >= recent_cutoff
    )
    in_recommendations = (
        has_user_recommendations
        and release_date is not None
        and release_date <= now
    )
    return in_games, in_releases, in_recommendations


def _catalog_base():
    """One row per game with statistics and at least one broadcast segment."""
    counts = (
        select(StreamGame.game_id, func.count().label("streams_count"))
        .group_by(StreamGame.game_id)
        .subquery()
    )
    return (
        select(
            Game.id, Game.name, GameStats.duration_minutes, GameStats.last_stream,
            counts.c.streams_count,
            func.row_number().over(order_by=(
                GameStats.duration_minutes.desc().nulls_last(), func.lower(Game.name), Game.id,
            )).label("rank"),
        )
        .join(counts, counts.c.game_id == Game.id)
        .join(GameStats, GameStats.game_id == Game.id)
    )


def _last_stream_id(source):
    return (
        select(StreamGame.stream_id)
        .join(Stream, Stream.id == StreamGame.stream_id)
        .where(StreamGame.game_id == source.c.id)
        .order_by(Stream.started_at.desc(), Stream.id.desc())
        .limit(1)
        .correlate(source)
        .scalar_subquery()
        .label("last_stream_id")
    )


def _page_tags(page):
    """Read both groups via the game_tags primary key, only for visible games."""
    value = func.coalesce(Tag.abbreviation, Tag.name)
    ordered = aggregate_order_by(literal(", "), Tag.name, Tag.id)
    platforms = func.string_agg(value, ordered).filter(
        Tag.tag_type == "platform", Tag.name.in_(_LIGHT_PLATFORMS),
    )
    genres = func.string_agg(value, ordered).filter(Tag.tag_type == "genre", value != "")
    return (
        select(func.concat_ws(literal(" | "), platforms, genres))
        .select_from(game_tag_links)
        .join(Tag, Tag.id == game_tag_links.c.tag_id)
        .where(game_tag_links.c.game_id == page.c.id)
        .correlate(page)
        .scalar_subquery().label("tags")
    )


def _details(page):
    return (
        select(
            page, Game.review_links, GameMetadataIGDB.steam_url,
            GameMetadataHLTB.hltb_all_styles, game_cover_url_expression(page.c.id).label("cover_url"),
            _last_stream_id(page), _page_tags(page),
        )
        .select_from(page)
        .join(Game, Game.id == page.c.id)
        .outerjoin(GameMetadataIGDB, GameMetadataIGDB.game_id == page.c.id)
        .outerjoin(GameMetadataHLTB, GameMetadataHLTB.game_id == page.c.id)
    )


def _with_flags(streamer_id):
    return _catalog_base().add_columns(streamer_games.c.liked, streamer_games.c.completed).outerjoin(
        streamer_games,
        (streamer_games.c.game_id == Game.id) & (streamer_games.c.streamer_id == streamer_id),
    )


def _catalog_item(row):
    return {
        "id": row.id, "name": row.name, "rank": int(row.rank),
        "streams_count": int(row.streams_count), "duration_minutes": row.duration_minutes,
        "last_stream": row.last_stream, "last_stream_id": row.last_stream_id,
        "hltb_all_styles": row.hltb_all_styles, "steam_url": row.steam_url,
        "cover_url": row.cover_url, "liked": bool(row.liked), "completed": bool(row.completed),
        "tags": row.tags, "review_links": row.review_links or [],
    }


async def get_game_list_views(
    session: AsyncSession, *, streamer_id: int, game_ids: list[int],
) -> dict[int, dict]:
    if not game_ids:
        return {}
    ranked = _with_flags(streamer_id).subquery()
    page = select(ranked).where(ranked.c.id.in_(game_ids)).cte("visible_games")
    rows = (await session.execute(_details(page))).all()
    return {row.id: _catalog_item(row) for row in rows}


def _catalog_query(streamer_id, query, limit, offset):
    base = _with_flags(streamer_id)
    conditions = []
    search = query.text_condition((Game.name,))
    if search is not None:
        conditions.append(search)
    if query.has("steam"):
        conditions.append(select(GameMetadataIGDB.game_id).where(
            GameMetadataIGDB.game_id == Game.id, GameMetadataIGDB.steam_url.is_not(None)
        ).exists())
    if query.has("review"):
        conditions.append(func.jsonb_array_length(Game.review_links) > 0)
    if query.has("liked"):
        conditions.append(streamer_games.c.liked.is_(True))
    if query.has("completed"):
        conditions.append(streamer_games.c.completed.is_(True))
    tags = tag_condition(Game.id, query.tags)
    if tags is not None:
        conditions.append(tags)
    if query.sort == "hltb":
        base = base.outerjoin(GameMetadataHLTB, GameMetadataHLTB.game_id == Game.id).add_columns(
            GameMetadataHLTB.hltb_all_styles.label("sort_hltb")
        )

    # Evaluate the predicate once without removing rows from the global rank.
    if conditions:
        base = base.add_columns(and_(*conditions).label("matches"))
    catalog = base.cte("catalog")
    count = func.count()
    summary = select(
        count.label("total_all"),
        (count.filter(catalog.c.matches) if conditions else count).label("total"),
        count.filter(catalog.c.liked).label("liked_count"),
        count.filter(catalog.c.completed).label("completed_count"),
    ).select_from(catalog).subquery()

    def order(source):
        key = {"rank": "rank", "name": "name", "hours": "duration_minutes",
               "streams": "streams_count", "hltb": "sort_hltb"}.get(query.sort, "last_stream")
        column = source.c[key]
        return (column.desc().nulls_last() if query.is_desc else column.asc().nulls_last(),
                source.c.name, source.c.id)

    selected = select(catalog)
    if conditions:
        selected = selected.where(catalog.c.matches)
    page = selected.order_by(*order(catalog)).offset(offset).limit(limit).cte("visible_games")
    # Keep the summary even for empty searches and offsets beyond the end.
    details = _details(page).subquery()
    return select(summary, details).select_from(summary.outerjoin(details, true())).order_by(*order(details))


async def list_games(
    session: AsyncSession, *, streamer_id: int, limit: int, offset: int, query: ListQuery | None = None,
) -> tuple[list[dict], int, int, dict[str, int]]:
    """Read counts and page in one PostgreSQL snapshot, including concurrent ETL."""
    statement = _catalog_query(streamer_id, query or ListQuery(), limit, offset)
    rows = (await session.execute(statement)).all()
    summary = rows[0]
    return (
        [_catalog_item(row) for row in rows if row.id is not None],
        summary.total, summary.total_all,
        {"liked": summary.liked_count, "completed": summary.completed_count},
    )


async def list_games_covers(session: AsyncSession) -> list[dict]:
    """Имя → обложка для всех игр (нужно для полосы обложек в «Стримах»)."""
    rows = (
        await session.execute(
            select(Game.id, Game.name, game_cover_url_expression(Game.id))
            .outerjoin(GameMetadataIGDB, GameMetadataIGDB.game_id == Game.id)
        )
    ).all()
    return [{"id": row[0], "name": row[1], "cover_url": row[2]} for row in rows]


async def list_games_filter_options(session: AsyncSession) -> dict[str, list[str]]:
    """Доступные значения тегов (жанры/платформы) — для меню фильтров."""
    rows = (await session.execute(
        select(Tag.tag_type, func.coalesce(Tag.abbreviation, Tag.name))
        .join(game_tag_links, game_tag_links.c.tag_id == Tag.id)
        .where(or_(Tag.tag_type == "genre", and_(
            Tag.tag_type == "platform", Tag.name.in_(_LIGHT_PLATFORMS),
        )))
        .distinct()
    )).all()
    return {
        "tags": sorted({value for kind, value in rows if kind == "genre" and value}),
        "platforms": sorted({value.lower() for kind, value in rows if kind == "platform" and value}),
    }


async def get_game_tags(session: AsyncSession, game_id: int) -> dict | None:
    game = await session.get(Game, game_id)
    if game is None:
        return None
    rows = await session.execute(
        select(Tag.tag_type, Tag.name)
        .join(game_tag_links, game_tag_links.c.tag_id == Tag.id)
        .where(game_tag_links.c.game_id == game_id)
        .order_by(func.lower(Tag.name), Tag.id)
    )
    result = {"game_id": game.id, "game_name": game.name, "genres": [], "platforms": []}
    for kind, name in rows:
        if kind in ("genre", "platform"):
            result[kind + "s"].append(name)
    return result


async def _resolve_game_tags(session, genres, platforms):
    names = {}
    for kind, values in (("genre", genres), ("platform", platforms)):
        for value in values:
            if name := value.strip():
                names.setdefault((kind, name.casefold()), name)
    if not names:
        return set()

    async def existing():
        # The small taxonomy is shared by all games. Python also folds Cyrillic on C-locale DBs.
        result = {}
        rows = await session.execute(
            select(Tag.tag_type, Tag.name, Tag.id)
            .where(Tag.tag_type.in_(("genre", "platform"))).order_by(Tag.id)
        )
        for kind, name, tag_id in rows:
            result.setdefault((kind, name.casefold()), tag_id)
        return result

    known = await existing()
    if not names.keys() <= known.keys():
        # Only creators serialize. Recheck after waiting for a differently cased spelling.
        await session.execute(select(func.pg_advisory_xact_lock(72401, 1)))
        known = await existing()
        missing = names.keys() - known.keys()
        if missing:
            await session.execute(
                pg_insert(Tag).values([
                    {"name": names[key], "tag_type": key[0], "created_at": utc_now_naive()}
                    for key in sorted(missing)
                ]).on_conflict_do_nothing(index_elements=[Tag.name, Tag.tag_type])
            )
            known = await existing()
    return {known[key] for key in names}


async def update_game_tags(
    session: AsyncSession, game_id: int, *, genres: list[str], platforms: list[str],
) -> dict | None:
    game = await session.get(Game, game_id, with_for_update={"key_share": True})
    if game is None:
        return None
    desired = await _resolve_game_tags(session, genres, platforms)
    current = set(await session.scalars(
        select(game_tag_links.c.tag_id).where(game_tag_links.c.game_id == game_id)
    ))
    if current - desired:
        await session.execute(game_tag_links.delete().where(
            game_tag_links.c.game_id == game_id, game_tag_links.c.tag_id.in_(current - desired)
        ))
    if desired - current:
        await session.execute(
            pg_insert(game_tag_links).on_conflict_do_nothing(),
            [{"game_id": game_id, "tag_id": tag_id} for tag_id in sorted(desired - current)],
        )
    return await get_game_tags(session, game_id)


async def get_game_description(session: AsyncSession, game_id: int) -> dict | None:
    game = await session.get(Game, game_id)
    if game is None:
        return None
    meta = await session.get(GameMetadataIGDB, game_id)
    return {
        "game_id": game.id,
        "game_name": game.name,
        "description_ru": meta.description_ru if meta else None,
        "description_short": meta.description_short if meta else None,
    }


async def update_game_description(
    session: AsyncSession,
    game_id: int,
    *,
    description_ru: str | None,
    description_short: str | None,
) -> dict | None:
    game = await session.get(Game, game_id)
    if game is None:
        return None
    meta = await session.get(GameMetadataIGDB, game_id)
    if meta is None:
        meta = GameMetadataIGDB(game_id=game_id, igdb_id=f"manual-{game_id}")
        session.add(meta)
    meta.description_ru = description_ru
    meta.description_short = description_short
    return await get_game_description(session, game_id)


async def list_game_streams(
    session: AsyncSession, game_id: int, *, limit: int = 50, offset: int = 0
) -> tuple[list[dict], int]:
    """Стримы по игре — постранично (догрузка на странице игры)."""
    return await _game_streams(session, game_id, limit=limit, offset=offset)


async def get_game(
    session: AsyncSession,
    game_id: int,
    *,
    streamer_id: int,
) -> dict | None:
    result = await session.execute(
        select(Game, GameStats, GameMetadataIGDB, GameMetadataHLTB,
               streamer_games.c.liked, streamer_games.c.completed, streamer_games.c.interested)
        .outerjoin(GameStats, GameStats.game_id == Game.id)
        .outerjoin(GameMetadataIGDB, GameMetadataIGDB.game_id == Game.id)
        .outerjoin(GameMetadataHLTB, GameMetadataHLTB.game_id == Game.id)
        .outerjoin(streamer_games, (streamer_games.c.game_id == Game.id)
                   & (streamer_games.c.streamer_id == streamer_id))
        .where(Game.id == game_id)
    )
    row = result.first()
    if not row:
        return None
    game, stats, igdb, hltb = row[:4]
    liked, completed, interested = bool(row.liked), bool(row.completed), bool(row.interested)

    tag_rows = (await session.execute(
        select(Tag.tag_type, Tag.name, func.coalesce(Tag.abbreviation, Tag.name))
        .join(game_tag_links, game_tag_links.c.tag_id == Tag.id)
        .where(game_tag_links.c.game_id == game.id)
        .order_by(Tag.name, Tag.id)
    )).all()
    genres = [value for kind, _, value in tag_rows if kind == "genre" and value]
    platforms = [value for kind, _, value in tag_rows if kind == "platform" and value]
    light = [value for kind, name, value in tag_rows if kind == "platform" and name in _LIGHT_PLATFORMS]
    tags = " | ".join(group for group in (", ".join(light), ", ".join(genres)) if group)

    game_streams, streams_count = await _game_streams(
        session, game.id, limit=GAME_STREAMS_PREVIEW, offset=0
    )
    rank = 0
    if streams_count > 0:
        ranked = _catalog_base().subquery()
        rank = int(
            (
                await session.execute(
                    select(ranked.c.rank).where(ranked.c.id == game.id)
                )
            ).scalar_one_or_none()
            or 0
        )
    recommenders = await game_recommenders(session, game.id)
    user_recommendations = await _user_recommendations_count(session, game.id)
    release_date = igdb.release_date if igdb else None
    cover_url = await get_game_cover_url(session, int(game.id))
    in_games, in_releases, in_recommendations = _sheets_presence(
        has_streams=streams_count > 0,
        has_recommendations=bool(recommenders),
        has_user_recommendations=user_recommendations > 0,
        release_date=release_date,
    )

    return {
        "id": game.id,
        "name": game.name,
        "review_links": game.review_links or [],
        "slug": game.slug,
        "game_type": game.game_type,
        "rank": rank,
        "streams_count": streams_count,
        "last_stream": stats.last_stream if stats else None,
        "last_stream_id": game_streams[0]["id"] if game_streams else None,
        "duration_minutes": stats.duration_minutes if stats else 0,
        "hltb_all_styles": hltb.hltb_all_styles if hltb else None,
        "steam_url": igdb.steam_url if igdb else None,
        "cover_url": cover_url,
        "liked": liked,
        "completed": completed,
        "tags": tags,
        "genres": genres,
        "platforms": platforms,
        "igdb_id": igdb.igdb_id if igdb else None,
        "release_date": release_date,
        "release_delta_days": release_delta_days(release_date),
        "description_ru": igdb.description_ru if igdb else None,
        "description_short": igdb.description_short if igdb else None,
        "description_en": igdb.description_en if igdb else None,
        "recommenders_list": recommenders,
        "recommenders_count": len(recommenders),
        "interested": interested,
        "hltb_id": hltb.hltb_id if hltb else None,
        "has_hltb_metadata": hltb is not None,
        "hltb_synced_at": hltb.synced_at if hltb else None,
        "hltb_last_refresh_attempt_at": game.hltb_last_refresh_attempt_at,
        "hltb_main_story": hltb.hltb_main_story if hltb else None,
        "hltb_main_extra": hltb.hltb_main_extra if hltb else None,
        "hltb_completionist": hltb.hltb_completionist if hltb else None,
        "hltb_coop": hltb.hltb_coop if hltb else None,
        "hltb_multiplayer": hltb.hltb_multiplayer if hltb else None,
        "streams": game_streams,
        "streams_total": streams_count,
        "in_games": in_games,
        "in_releases": in_releases,
        "in_recommendations": in_recommendations,
    }
