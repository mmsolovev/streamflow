"""Keep the catalog query budget and PostgreSQL concurrency guarantees executable."""
import asyncio
from datetime import datetime
from unittest.mock import AsyncMock, Mock

from sqlalchemy import event, select

from backend.repositories import games
from backend.repositories.list_query import ListQuery
from database.models import (
    Game, GameMetadataHLTB, GameMetadataIGDB, GameStats, Stream, StreamGame, Tag,
    User, game_tags, streamer_games,
)
from pipeline.load import load_game_meta as meta
from pipeline.ingest.igdb_api import _metadata_from_payload
from pipeline.orchestrator import import_igdb_releases as releases
from services import game_metadata_service


async def test_catalog_snapshot_and_query_budget(pg_session):
    db = pg_session
    now = datetime(2026, 1, 1)
    user, other = User(), User()
    streams = [Stream(external_id=str(i), started_at=now) for i in range(2)]
    a, b, c, skipped, no_stats = [Game(name=name) for name in ("Z", "Alpha", "Beta", "Skip", "Unknown")]
    b.review_links = [{"title": "Review", "url": "https://example.invalid/review"}]
    genre = Tag(name="Action", tag_type="genre")
    pc = Tag(name="PC (Microsoft Windows)", tag_type="platform", abbreviation="PC")
    db.add_all([user, other, *streams, a, b, c, skipped, no_stats, genre, pc])
    await db.flush()
    for game, minutes in ((a, 90), (b, 90), (c, None), (skipped, 200)):
        db.add(GameStats(game_id=game.id, duration_minutes=minutes, synced_at=now,
                         last_stream=now if minutes else None))
    for pos, game in enumerate((a, b, b, c, no_stats)):
        db.add(StreamGame(game_id=game.id, stream_id=streams[0].id, position=pos))
    db.add(StreamGame(game_id=b.id, stream_id=streams[1].id, position=0))
    db.add(GameMetadataHLTB(game_id=b.id, hltb_all_styles=22))
    db.add(GameMetadataIGDB(game_id=b.id, igdb_id="77", steam_url="https://example.invalid"))
    await db.execute(game_tags.insert(), [{"game_id": b.id, "tag_id": t.id} for t in (pc, genre)])
    await db.execute(streamer_games.insert(), [
        {"streamer_id": uid, "game_id": game.id, "liked": True, "completed": completed}
        for uid, game, completed in [(user.id, a, False), (user.id, b, True),
                                     (user.id, skipped, True), (other.id, c, True)]
    ])
    await db.flush()
    engine = db.get_bind()
    queries = []

    def count(*args):
        queries.append(1)

    async def read(*, offset=0, limit=100, **params):
        queries.clear()
        event.listen(engine, "before_cursor_execute", count)
        try:
            rows, total, all_count, counts = await games.list_games(
                db, streamer_id=user.id, limit=limit, offset=offset, query=ListQuery(**params),
            )
        finally:
            event.remove(engine, "before_cursor_execute", count)
        assert len(queries) == 1
        assert all_count == 3 and counts == {"liked": 2, "completed": 1}
        return rows, total

    rows, total = await read(sort="rank")
    assert total == 3
    assert [(item["id"], item["rank"]) for item in rows] == [(b.id, 1), (a.id, 2), (c.id, 3)]
    assert rows[0]["tags"] == "PC | Action" and rows[2]["tags"] == ""
    assert rows[0]["streams_count"] == 3 and rows[0]["last_stream_id"] == streams[1].id
    assert rows[0]["review_links"] == b.review_links
    assert (await games.get_game_list_views(db, streamer_id=user.id, game_ids=[b.id]))[b.id] == rows[0]
    detail = await games.get_game(db, b.id, streamer_id=user.id)
    for key in ("rank", "tags", "liked", "completed", "streams_count", "hltb_all_styles", "steam_url"):
        assert detail[key] == rows[0][key]
    assert detail["streams_total"] == 3
    assert await read(search="absent") == ([], 0)
    assert await read(offset=3) == ([], 3)
    assert await read(filters=["liked"], limit=1, offset=1) == ([rows[1]], 2)
    assert await read(filters=["completed", "review", "steam", "tag:other", "tag:pc"]) == ([rows[0]], 1)
    assert await read(search="z") == ([rows[1]], 1)
    for key in ("hltb", "hours", "last", "streams", "rank", "name"):
        for direction in ("asc", "desc"):
            page, _ = await read(sort=key, direction=direction)
            if key == "hltb":
                assert [item["id"] for item in page] == [b.id, c.id, a.id]
            if key in ("hours", "last"):
                assert page[-1]["id"] == c.id
            assert (await read(sort=key, direction=direction, limit=1, offset=1))[0] == page[1:2]


async def test_parallel_tags_are_atomic_and_casefolded(pg_sessions):
    async with pg_sessions() as db:
        a, b = Game(name="First"), Game(name="Second")
        db.add_all([a, b])
        await db.commit()

    async def update(game_id, names):
        async with pg_sessions() as db:
            view = await games.update_game_tags(db, game_id, genres=names, platforms=["Shared"])
            await db.commit()
            return view

    results = await asyncio.gather(update(a.id, ["Shared", "SHARED", "Тест"]), update(b.id, ["shared", "тест"]))
    assert results[0]["genres"] == results[1]["genres"]
    assert results[0]["platforms"] == ["Shared"]
    assert len(results[0]["genres"]) == 2
    await asyncio.gather(update(a.id, ["A", "B"]), update(a.id, ["C", "D"]))
    async with pg_sessions() as db:
        assert (await games.get_game_tags(db, a.id))["genres"] in (["A", "B"], ["C", "D"])


async def test_concurrent_metadata_creation_preserves_distinct_fields(pg_sessions):
    async with pg_sessions() as db:
        game = Game(name="Game")
        db.add(game)
        await db.commit()

    async def patch(hltb, igdb):
        async with pg_sessions() as db:
            await meta.apply_hltb_patch(db, game_id=game.id, patch=hltb)
            await meta.apply_igdb_patch(db, game_id=game.id, igdb_id="12", patch=igdb)
            await db.commit()

    await asyncio.gather(patch({"hltb_main_story": 2}, {"description_en": "Text"}),
                         patch({"hltb_all_styles": 3}, {"igdb_score": 88}))
    async with pg_sessions() as db:
        times = await db.scalar(select(GameMetadataHLTB))
        info = await db.scalar(select(GameMetadataIGDB))
        assert (times.hltb_main_story, times.hltb_all_styles) == (2, 3)
        assert (info.description_en, info.igdb_score) == ("Text", 88)


async def test_concurrent_igdb_mapping_has_one_winner(pg_sessions, monkeypatch):
    async with pg_sessions() as session:
        games_to_link = [Game(name="Left"), Game(name="Right")]
        session.add_all(games_to_link)
        await session.commit()

    ready = asyncio.Barrier(2)

    async def lookup(key):
        await ready.wait()
        return _metadata_from_payload({"id": int(key), "name": "Shared"})

    monkeypatch.setattr(game_metadata_service, "fetch_igdb_metadata_by_id", lookup)

    async def refresh(game_id):
        async with pg_sessions() as session:
            try:
                await game_metadata_service.refresh_game_igdb(session, game_id=game_id, igdb_id="711")
                await session.commit()
                return "saved"
            except game_metadata_service.IGDBMappingConflict:
                return "conflict"

    outcomes = await asyncio.gather(*(refresh(game.id) for game in games_to_link))
    assert sorted(outcomes) == ["conflict", "saved"]


async def test_enrichment_batches_requested_ids_in_one_query(pg_session):
    db = pg_session
    entries = [Game(name=f"Game {i}") for i in range(100)]
    db.add_all(entries)
    await db.flush()
    db.add(GameMetadataHLTB(game_id=entries[1].id, hltb_all_styles=10))
    await db.flush()
    engine = db.get_bind()
    queries = []

    def count(*args):
        queries.append(1)

    event.listen(engine, "before_cursor_execute", count)
    try:
        assert await meta.select_igdb_enrichment_candidates(db, only_game_ids=set()) == []
        assert not queries
        subset = entries[1:80]
        rows = await meta.select_igdb_enrichment_candidates(db, only_game_ids={g.id for g in subset})
        assert [row.game_id for row in rows] == [g.id for g in subset]
        assert rows[0].has_hltb and not rows[-1].has_hltb
        assert len(queries) == 1
    finally:
        event.remove(engine, "before_cursor_execute", count)


async def test_import_guard_and_savepoint_survive_release_conflict(pg_sessions, monkeypatch):
    items = [_metadata_from_payload({"id": key, "name": name, "genres": [{"name": "Bench"}]})
             for key, name in [(71, "First"), (71, "Collision"), (73, "Last")]]
    monkeypatch.setattr(releases, "ingest_top_upcoming_games", AsyncMock(return_value=items))
    monkeypatch.setattr(releases, "get_logger", lambda *_: Mock())
    calls = []

    async def note(session, game_id):
        async with pg_sessions() as contender:
            assert not await meta.try_catalog_import(contender)
        calls.append(game_id)

    monkeypatch.setattr(releases, "add_upcoming_release_note", note)
    async with pg_sessions() as owner:
        owner.add(Tag(name="Bench", tag_type="genre"))
        await owner.commit()
        assert await meta.try_catalog_import(owner)
        assert await releases._run() == 1
        assert not calls
        await owner.rollback()
    await releases._run()
    async with pg_sessions() as check:
        assert await meta.try_catalog_import(check)
        assert list(await check.scalars(select(Game.name).order_by(Game.id))) == ["First", "Last"]
        assert list(await check.scalars(select(game_tags.c.game_id).order_by(game_tags.c.game_id))) == calls
