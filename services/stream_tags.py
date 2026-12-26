"""Shared stream tag rules. Callers own the transaction."""
from collections import defaultdict
from itertools import batched

from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import (
    Game, Stream, StreamGame, Tag, game_tags, stream_tag_overrides as overrides,
    stream_tags, streamers_on_stream,
)


async def lock_stream(session: AsyncSession, stream_id: int):
    await session.flush()
    # FOR NO KEY UPDATE serializes writers while allowing FK checks for child rows.
    return (await session.execute(
        select(Stream.id, Stream.title).where(Stream.id == stream_id).with_for_update(key_share=True)
    )).one_or_none()


async def _automatic_for_streams(session, streams):
    ids = [stream.id for stream in streams]
    names = defaultdict(set)
    result = defaultdict(set)
    for stream in streams:
        if "irl" in (stream.title or "").casefold():
            names[stream.id].add("IRL")
    genres = (
        select(game_tags.c.game_id, game_tags.c.tag_id)
        .join(Tag, Tag.id == game_tags.c.tag_id)
        .where(Tag.tag_type == "genre").subquery()
    )
    rows = await session.execute(
        select(StreamGame.stream_id, Game.name, genres.c.tag_id)
        .join(Game, Game.id == StreamGame.game_id)
        .outerjoin(genres, genres.c.game_id == StreamGame.game_id)
        .where(StreamGame.stream_id.in_(ids))
    )
    for stream_id, name, genre in rows:
        if genre is not None:
            result[stream_id].add(genre)
        key = (name or "").casefold()
        if key in {"just chatting", "общение"}:
            names[stream_id].add("Общение")
        if key == "irl":
            names[stream_id].add("IRL")
    for stream_id in await session.scalars(
        select(streamers_on_stream.c.stream_id).where(streamers_on_stream.c.stream_id.in_(ids)).distinct()
    ):
        names[stream_id].add("Кооп")
    if names:
        lookup = dict((await session.execute(
            select(Tag.name, Tag.id).where(Tag.tag_type == "stream", Tag.name.in_(["IRL", "Общение", "Кооп"]))
        )).all())
        for stream_id, tags in names.items():
            result[stream_id].update(lookup[name] for name in tags if name in lookup)
    return result


async def automatic_ids(session: AsyncSession, stream) -> set[int]:
    return (await _automatic_for_streams(session, [stream]))[stream.id]


def _desired(automatic, rules):
    included = {key for key, value in rules.items() if value != "exclude"}
    excluded = {key for key, value in rules.items() if value == "exclude"}
    return (automatic | included) - excluded


async def sync_many(session: AsyncSession, stream_ids) -> None:
    """Refresh ETL tags in bounded batches, taking the same locks as the editor."""
    await session.flush()
    for batch in batched(sorted(set(stream_ids)), 500):
        streams = (await session.execute(
            select(Stream.id, Stream.title).where(Stream.id.in_(batch))
            .order_by(Stream.id).with_for_update(key_share=True)
        )).all()
        if not streams:
            continue
        automatic = await _automatic_for_streams(session, streams)
        rules = defaultdict(dict)
        for sid, tid, decision in await session.execute(
            select(overrides).where(overrides.c.stream_id.in_(batch))
        ):
            rules[sid][tid] = decision
        current = set((await session.execute(
            select(stream_tags.c.stream_id, stream_tags.c.tag_id).where(stream_tags.c.stream_id.in_(batch))
        )).all())
        target = {(stream.id, tid) for stream in streams
                  for tid in _desired(automatic[stream.id], rules[stream.id])}
        for removed in batched(sorted(current - target), 2000):
            await session.execute(stream_tags.delete().where(
                tuple_(stream_tags.c.stream_id, stream_tags.c.tag_id).in_(removed)
            ))
        if target - current:
            await session.execute(stream_tags.insert(), [
                {"stream_id": sid, "tag_id": tid} for sid, tid in sorted(target - current)
            ])


async def visible_ids(session, stream_id):
    return set(await session.scalars(
        select(stream_tags.c.tag_id).where(stream_tags.c.stream_id == stream_id)
    ))


async def decisions(session, stream_id):
    return dict((await session.execute(
        select(overrides.c.tag_id, overrides.c.decision).where(overrides.c.stream_id == stream_id)
    )).all())


async def reconcile(session: AsyncSession, stream, *, requested: set[int] | None = None,
                    reset: set[int] | None = None) -> None:
    """The caller holds the stream lock. Only changed links express editor intent."""
    current = await visible_ids(session, stream.id)
    automatic = await automatic_ids(session, stream)
    old = await decisions(session, stream.id)
    rules = old.copy()
    if requested is not None:
        for tag_id in current - requested:
            rules[tag_id] = "exclude"
        for tag_id in requested - current:
            if tag_id in automatic:
                rules.pop(tag_id, None)
            else:
                rules[tag_id] = "include"
        for tag_id in reset or ():
            rules.pop(tag_id, None)

    changed = {key for key in old.keys() | rules.keys() if old.get(key) != rules.get(key)}
    if changed:
        await session.execute(overrides.delete().where(
            overrides.c.stream_id == stream.id, overrides.c.tag_id.in_(changed)
        ))
        rows = [{"stream_id": stream.id, "tag_id": key, "decision": rules[key]}
                for key in changed if key in rules]
        if rows:
            await session.execute(overrides.insert(), rows)

    desired = _desired(automatic, rules)
    if current - desired:
        await session.execute(stream_tags.delete().where(
            stream_tags.c.stream_id == stream.id, stream_tags.c.tag_id.in_(current - desired)
        ))
    if desired - current:
        await session.execute(stream_tags.insert(), [
            {"stream_id": stream.id, "tag_id": key} for key in desired - current
        ])


async def sync_stream_tags(session: AsyncSession, stream: Stream) -> None:
    await session.flush()
    locked = await lock_stream(session, stream.id)
    if locked is not None:
        await reconcile(session, locked)
