from __future__ import annotations

"""
Load layer: writes targeting `stream_games` table (StreamGame).
"""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import Game, Stream, StreamGame, Tag, game_tags, stream_tags, streamers_on_stream
from pipeline.load.load_games import get_or_create_game


def unique_in_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for v in values:
        if v in seen:
            continue
        seen.add(v)
        out.append(v)
    return out


async def sync_stream_games(session: AsyncSession, stream: Stream, game_names: list[str], game_cache: dict[str, Game]) -> bool:
    """
    Ensures Stream.stream_games match the given ordered list of names.
    Returns True if association changed.
    """
    desired_names = unique_in_order([n for n in game_names if n])
    game_ids = []
    for name in desired_names:
        game = await get_or_create_game(session, game_cache, name, source="twitchtracker")
        if game.id not in game_ids:
            game_ids.append(game.id)

    # The summary contains distinct games. A detailed import can have several
    # segments per game, so never collapse those rows into one.
    existing = {}
    for sg in sorted(stream.stream_games, key=lambda row: row.position):
        existing.setdefault(sg.game_id, []).append(sg)
    if list(existing) == game_ids:
        return False

    # Free unique (stream_id, position) slots before swaps, keeping per-game metrics.
    ordered = [
        row for game_id in game_ids
        for row in (existing.get(game_id) or [StreamGame(game_id=game_id)])
    ]
    await reserve_positions(session, stream.stream_games, len(ordered))
    for position, sg in enumerate(ordered):
        sg.position = position
    stream.stream_games = ordered
    return True


async def reserve_positions(session: AsyncSession, rows: list[StreamGame], count: int) -> None:
    if not rows:
        return
    offset = max(count, max(row.position for row in rows) + 1)
    for index, row in enumerate(rows):
        row.position = offset + index
    await session.flush()


async def sync_stream_tags(session: AsyncSession, stream: Stream) -> None:
    """Add current game tags and automatic stream tags without removing manual links."""
    await session.flush()
    game_rows = await session.execute(
        select(StreamGame.game_id, Game.name)
        .join(Game, Game.id == StreamGame.game_id)
        .where(StreamGame.stream_id == stream.id)
    )
    game_data = game_rows.all()
    game_ids = [int(game_id) for game_id, _ in game_data]
    tag_ids: set[int] = set()
    if game_ids:
        result = await session.execute(
            select(game_tags.c.tag_id)
            .join(Tag, Tag.id == game_tags.c.tag_id)
            .where(game_tags.c.game_id.in_(game_ids), Tag.tag_type == "genre")
        )
        tag_ids.update(int(tag_id) for tag_id in result.scalars().all())

    stream_game_names = [name for _, name in game_data if name]
    automatic_names: list[tuple[str, str]] = []
    if any(name.casefold() in {"just chatting", "общение"} for name in stream_game_names):
        automatic_names.append(("Общение", "stream"))
    if "irl" in (stream.title or "").casefold() or any(
        name.casefold() == "irl" for name in stream_game_names
    ):
        automatic_names.append(("IRL", "stream"))
    has_participants = await session.execute(
        select(streamers_on_stream.c.stream_id)
        .where(streamers_on_stream.c.stream_id == stream.id)
        .limit(1)
    )
    if has_participants.first() is not None:
        automatic_names.append(("Кооп", "stream"))

    for name, tag_type in automatic_names:
        tag_id = (
            await session.execute(
                select(Tag.id).where(Tag.name == name, Tag.tag_type == tag_type).limit(1)
            )
        ).scalar_one_or_none()
        if tag_id is not None:
            tag_ids.add(int(tag_id))

    if tag_ids:
        await session.execute(
            insert(stream_tags).on_conflict_do_nothing(),
            [{"stream_id": stream.id, "tag_id": tag_id} for tag_id in tag_ids],
        )


__all__ = ["sync_stream_games", "sync_stream_tags", "unique_in_order"]
