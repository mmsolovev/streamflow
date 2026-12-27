"""Stream tag ownership across imports, editor operations and runtime writes."""
import asyncio
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from backend.repositories import streams
from backend.repositories.list_query import ListQuery
from database.models import (
    Game, Stream, StreamRuntimeSession, Tag, User, UserProfile, game_tags, stream_tag_overrides, stream_tags,
)
from pipeline.delivery.sheets_streams import _build_stream_row, _stream_query
from pipeline.ingest.twitchtracker_parser import TwitchTrackerStreamRow
from pipeline.load.load_streams import sync_streams
from pipeline.orchestrator.audit_stream_tags import discrepancies
from runtime import repository
from services import stream_tags as rules


async def test_import_editor_genres_and_finalization(pg_session):
    db = pg_session
    game = Game(name="Test Game")
    first, second, third = [Tag(name=name, tag_type="genre") for name in ("One", "Two", "Three")]
    db.add_all([game, first, second, third])
    await db.flush()
    await db.execute(game_tags.insert(), [{"game_id": game.id, "tag_id": tag.id} for tag in (first, second)])
    row = TwitchTrackerStreamRow(datetime(2026, 1, 1, 20), 2, 10, 20, 1, 100, "Test", [game.name])
    await sync_streams(db, [row], {})
    stream = (await db.scalars(select(Stream))).one()
    sid = stream.id
    assert set((await streams.get_stream_tags(db, sid))["tags"]) == {"One", "Two"}
    view = await streams.update_stream_tags(db, sid, ["Two", "Custom", " custom "])
    assert view["tags"] == ["Custom", "Two"]
    assert {r["name"]: r["decision"] for r in view["overrides"]} == {"Custom": "include", "One": "exclude"}
    await db.commit()
    await sync_streams(db, [row], {})
    assert (await streams.get_stream_tags(db, sid))["tags"] == ["Custom", "Two"]
    await db.execute(game_tags.delete().where(game_tags.c.tag_id == second.id))
    await db.execute(game_tags.insert().values(game_id=game.id, tag_id=third.id))
    await sync_streams(db, [replace(row, title="Updated")], {})
    await db.commit()
    db.expunge_all()
    stream = await db.get(Stream, sid)
    expected = {"Custom", "Three"}
    assert set((await streams.get_stream(db, sid))["tags"]) == expected
    assert set((await streams.list_streams_filter_options(db))["tags"]) == expected
    for name in ("Custom", "One", "Two", "Three"):
        rows, total, *_ = await streams.list_streams(
            db, limit=10, offset=0, query=ListQuery(filters=["tag:" + name])
        )
        assert total == int(name in expected)
        if rows:
            assert set(rows[0]["tags"]) == expected
    export = (await db.execute(_stream_query().where(Stream.id == sid))).one()
    assert set(_build_stream_row(export)[10].split(", ")) == expected

    runtime = StreamRuntimeSession(stream_id=sid, twitch_stream_id="123", started_at=stream.started_at)
    db.add(runtime)
    await db.flush()
    # No game samples: finalization removes old game segments and their automatic genres.
    await repository.finalize_session(db, runtime, ended_at=stream.started_at + timedelta(hours=2), reason="offline")
    assert (await streams.get_stream_tags(db, sid))["tags"] == ["Custom"]
    db.expunge_all()
    await sync_streams(db, [row], {})
    assert set((await streams.get_stream_tags(db, sid))["tags"]) == expected
    view = await streams.update_stream_tags(db, sid, list(expected), reset_tags=["One", "Custom"])
    assert set(view["tags"]) == {"One", "Three"}
    assert view["overrides"] == []


async def test_coop_exclusion_and_manual_pin(pg_session):
    db = pg_session
    stream = Stream(external_id="live")
    user = User(twitch_user_id="1", profiles=[UserProfile(login="guest")])
    db.add_all([stream, user])
    if not await db.scalar(select(Tag.id).filter_by(name="Кооп", tag_type="stream")):
        db.add(Tag(name="Кооп", tag_type="stream"))
    await db.flush()
    sid = stream.id
    await streams.add_stream_participant(db, sid, "guest")
    await streams.update_stream_tags(db, sid, [])
    await streams.remove_stream_participant(db, sid, user.id)
    await streams.add_stream_participant(db, sid, "guest")
    assert not await rules.visible_ids(db, sid)
    view = await streams.update_stream_tags(db, sid, ["Кооп"])
    assert not view["overrides"]
    await streams.remove_stream_participant(db, sid, user.id)
    assert not await rules.visible_ids(db, sid)
    await streams.update_stream_tags(db, sid, ["Кооп"])
    await streams.add_stream_participant(db, sid, "guest")
    await streams.remove_stream_participant(db, sid, user.id)
    assert (await streams.get_stream_tags(db, sid))["tags"] == ["Кооп"]


async def test_stale_editor_cannot_remove_new_tags(pg_session):
    stream = Stream(external_id="sample")
    pg_session.add(stream)
    await pg_session.flush()
    await streams.update_stream_tags(pg_session, stream.id, ["Pinned"])
    with pytest.raises(streams.StreamTagsChanged):
        await streams.update_stream_tags(pg_session, stream.id, [], expected_tags=[])
    assert (await streams.get_stream_tags(pg_session, stream.id))["tags"] == ["Pinned"]


async def test_legacy_difference_is_reported_without_cleanup(pg_session):
    db = pg_session
    stream = Stream(external_id="historical", title="IRL")
    tag = Tag(name="Legacy", tag_type="stream")
    db.add_all([stream, tag])
    await db.flush()
    link = dict(stream_id=stream.id, tag_id=tag.id)
    await db.execute(stream_tags.insert().values(**link))
    await db.execute(stream_tag_overrides.insert().values(**link, decision="legacy"))
    assert [row async for row in discrepancies(db)] == [
        {"stream_id": stream.id, "legacy_only": ["Legacy"], "automatic_only": ["IRL"]}
    ]
    await rules.sync_stream_tags(db, stream)
    assert tag.id in await rules.visible_ids(db, stream.id)
    view = await streams.update_stream_tags(db, stream.id, ["Legacy", "IRL"], reset_tags=["Legacy"])
    assert view["tags"] == ["IRL"]


async def test_import_reads_editor_commit_after_stream_lock(pg_sessions):
    async with pg_sessions() as editor, pg_sessions() as loader:
        stream = Stream(external_id="lock", title="IRL")
        editor.add(stream)
        if not await editor.scalar(select(Tag.id).filter_by(name="IRL", tag_type="stream")):
            editor.add(Tag(name="IRL", tag_type="stream"))
        await rules.sync_stream_tags(editor, stream)
        await editor.commit()
        copy = await loader.get(Stream, stream.id)
        await streams.update_stream_tags(editor, stream.id, ["Pinned"])
        task = asyncio.create_task(rules.sync_stream_tags(loader, copy))
        try:
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(asyncio.shield(task), timeout=0.1)
        finally:
            await editor.commit()
            await task
        assert (await streams.get_stream_tags(loader, stream.id))["tags"] == ["Pinned"]


async def test_bulk_sync_handles_overrides_across_batch_boundary(pg_session):
    db = pg_session
    rows = [Stream(external_id=f"batch-{i}", title="IRL") for i in range(501)]
    db.add_all(rows)
    await db.flush()
    ids = sorted(row.id for row in rows)
    await rules.sync_many(db, reversed(ids))
    for sid in ids[-2:]:
        assert (await streams.get_stream_tags(db, sid))["tags"] == ["IRL"]
        await streams.update_stream_tags(db, sid, ["Pinned"])
    await rules.sync_many(db, [*ids, ids[-1]])
    assert (await streams.get_stream_tags(db, ids[0]))["tags"] == ["IRL"]
    for sid in ids[-2:]:
        view = await streams.get_stream_tags(db, sid)
        assert view["tags"] == ["Pinned"]
        assert {r["name"]: r["decision"] for r in view["overrides"]} == {"Pinned": "include", "IRL": "exclude"}
