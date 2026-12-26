from __future__ import annotations

"""
Load layer: writes targeting `stream_games` table (StreamGame).
"""

from sqlalchemy.ext.asyncio import AsyncSession

from database.models import Game, Stream, StreamGame
from services.stream_tags import sync_stream_tags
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


__all__ = ["sync_stream_games", "sync_stream_tags", "unique_in_order"]
