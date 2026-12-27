"""Read worksheet data in sets. Keep tags and authors separate to avoid multiplying votes."""
from collections import defaultdict

from sqlalchemy import Integer, any_, bindparam, func, or_, select
from sqlalchemy.dialects.postgresql import ARRAY

from database.models import (
    Game, GameMetadataHLTB, GameMetadataIGDB, GameStats, Stream, StreamGame,
    Tag, UserProfile, game_recommendations, game_tags, streamer_games,
)
from pipeline.delivery.sheets_utils import build_tags_text


async def _tags(session, ids):
    platform = or_(
        Tag.name.in_(("PC (Microsoft Windows)", "PlayStation 4", "PlayStation 5")),
        Tag.abbreviation.in_(("PC", "PS4", "PS5")),
    )
    result = await session.execute(
        select(game_tags.c.game_id, Tag.tag_type, func.coalesce(Tag.abbreviation, Tag.name))
        .join(Tag, Tag.id == game_tags.c.tag_id)
        .where(game_tags.c.game_id == any_(ids),
               (Tag.tag_type == "genre") | ((Tag.tag_type == "platform") & platform))
        .order_by(game_tags.c.game_id, Tag.name, Tag.id)
    )
    groups = defaultdict(list)
    for game_id, kind, value in result:
        groups[game_id, kind].append(value)
    return {key: ", ".join(values) for key, values in groups.items()}


def _ids(rows):
    # One array parameter, including for exports larger than the asyncpg bind limit.
    return bindparam("game_ids", [row["id"] for row in rows], type_=ARRAY(Integer))


def _flags(streamer_id):
    return (streamer_games.c.game_id == Game.id) & (streamer_games.c.streamer_id == streamer_id)


async def played_games(session, streamer_id):
    played = (
        select(StreamGame.game_id, func.max(Stream.started_at).label("last_stream"))
        .join(Stream, Stream.id == StreamGame.stream_id)
        .group_by(StreamGame.game_id).subquery()
    )
    result = await session.execute(
        select(Game.id, Game.name, played.c.last_stream, GameStats.streams_count,
               GameStats.duration_minutes, GameMetadataHLTB.hltb_all_styles,
               GameMetadataIGDB.steam_url, streamer_games.c.liked, streamer_games.c.completed)
        .select_from(Game)
        .join(played, played.c.game_id == Game.id)
        .join(GameStats, GameStats.game_id == Game.id)
        .outerjoin(GameMetadataHLTB, GameMetadataHLTB.game_id == Game.id)
        .outerjoin(GameMetadataIGDB, GameMetadataIGDB.game_id == Game.id)
        .outerjoin(streamer_games, _flags(streamer_id))
    )
    rows = [dict(row) for row in result.mappings()]
    if rows:
        tags = await _tags(session, _ids(rows))
        for row in rows:
            key = row.pop("id")
            row["liked"] = bool(row["liked"])
            row["completed"] = bool(row["completed"])
            row["tags"] = build_tags_text(tags.get((key, "platform")), tags.get((key, "genre")))
    return rows


async def recommended_games(session, now, *, upcoming=False, streamer_id=None):
    rec = game_recommendations.c
    votes = select(rec.game_id, func.count().label("votes_count")).group_by(rec.game_id).subquery()
    igdb = GameMetadataIGDB
    query = (
        select(Game.id, Game.name, igdb.release_date, igdb.steam_url, votes.c.votes_count)
        .select_from(Game)
        .join(igdb, igdb.game_id == Game.id)
        .join(votes, votes.c.game_id == Game.id)
        .order_by(igdb.release_date.asc().nulls_last(), Game.name)
    )
    if upcoming:
        query = (
            query.add_columns(igdb.description_short, igdb.description_ru, igdb.description_en,
                              func.coalesce(streamer_games.c.interested, False).label("streamer_interested"))
            .outerjoin(streamer_games, _flags(streamer_id))
            .where((igdb.release_date > now) | igdb.release_date.is_(None))
        )
    else:
        query = query.add_columns(igdb.igdb_score).where(igdb.release_date <= now)

    rows = [dict(row) for row in (await session.execute(query)).mappings()]
    if not rows:
        return []
    ids = _ids(rows)
    tags = await _tags(session, ids)
    profiles = await session.execute(
        select(rec.game_id, UserProfile.login, UserProfile.display_name)
        .select_from(game_recommendations).join(UserProfile, UserProfile.user_id == rec.user_id)
        .where(rec.game_id == any_(ids), UserProfile.is_current.is_(True))
        .order_by(rec.game_id, rec.created_at, rec.user_id)
    )
    authors = defaultdict(list)
    for game_id, login, name in profiles:
        authors[game_id].append({"user_login": login, "display_name": name})
    for row in rows:
        key = row.pop("id")
        row["platforms_text"] = tags.get((key, "platform"), "")
        row["genres_text"] = tags.get((key, "genre"), "")
        row["recommenders"] = authors[key]
    return rows
