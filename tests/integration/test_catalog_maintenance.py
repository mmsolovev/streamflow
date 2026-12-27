from dataclasses import replace
from datetime import datetime, timedelta

from sqlalchemy import select

from database.models import Game, Stream, StreamGame, StreamRuntimeSession, StreamTitle
from pipeline.ingest.twitchtracker_parser import StreamGameEntry, StreamPageData, TitleChange
from pipeline.orchestrator import (
    aggregate_streams, backfill_stream_participants_from_titles as backfill,
    import_twitchtracker_stream_pages as tracker, normalize_time,
)
from utils.time_utils import tracker_to_utc


async def test_stream_page_preflight_preserves_existing_then_authoritative(pg_sessions, tmp_path, monkeypatch):
    local = datetime(2026, 1, 5, 18)
    start = tracker_to_utc(local)
    page = StreamPageData(local, start, start + timedelta(hours=1), 60, 10, 15, 2,
                          [TitleChange("18:00", None, "First")],
                          [StreamGameEntry("Example", "444", 10, 15, 60, 2)])
    async with pg_sessions() as db:
        stream = Stream(started_at=start, duration_minutes=80)
        game = Game(name="Example")
        db.add_all([stream, game])
        await db.commit()
        assert await tracker.run(root=tmp_path) == 1
        pages = tmp_path / "storage" / "pages" / "streams_tt"
        pages.mkdir(parents=True)
        path = pages / "stream_2026-01-05_18-00.html"
        path.touch()
        monkeypatch.setattr(tracker, "parse_stream_page_html", lambda _: page)
        assert await tracker.run(root=tmp_path, page_name="missing.html", apply=True) == 1
        assert await tracker.run(root=tmp_path) == 0
        assert await db.scalar(select(StreamGame.id)) is None
        assert await tracker.run(root=tmp_path, apply=True) == 0
        await db.refresh(stream)
        assert stream.duration_minutes == 80 and stream.ended_at == page.ended_at
        assert await db.scalar(select(StreamGame.game_id)) == game.id

        page = replace(page, games=[StreamGameEntry("Example", "444", 10, 15, 58, 2)])
        assert await tracker.run(root=tmp_path, apply=True, authoritative=True) == 0
        await db.refresh(stream)
        assert stream.duration_minutes == 60
        assert list(await db.scalars(select(StreamTitle.title))) == ["First"]
        assert list(await db.scalars(select(StreamGame.duration_minutes))) == [58]

        page = replace(page, games=[StreamGameEntry("Unknown", None, 0, 0, 60, 0)])
        assert await tracker.run(root=tmp_path, apply=True, authoritative=True) == 1
        assert list(await db.scalars(select(StreamGame.duration_minutes))) == [58]


async def test_time_conversion_preview_skips_runtime_and_moves_titles(pg_sessions):
    local = datetime(2025, 12, 1, 17)
    async with pg_sessions() as db:
        history = Stream(started_at=local, title="Archive")
        live = Stream(started_at=local + timedelta(days=1))
        db.add_all([history, live])
        await db.flush()
        db.add_all([StreamTitle(stream_id=history.id, title="Archive", started_at=local),
                    StreamRuntimeSession(stream_id=live.id, twitch_stream_id="55", started_at=live.started_at)])
        await db.commit()
        await normalize_time.run(apply=False)
        await db.refresh(history)
        assert history.started_at == local
        await normalize_time.run(apply=True)
        await db.refresh(history)
        await db.refresh(live)
        assert history.started_at == tracker_to_utc(local)
        assert await db.scalar(select(StreamTitle.started_at)) == history.started_at
        assert live.started_at == local + timedelta(days=1)


async def test_maintenance_preview_does_not_publish_changes(pg_sessions, monkeypatch):
    from unittest.mock import AsyncMock

    async with pg_sessions() as db:
        db.add(Stream(title="Initial", started_at=datetime(2026, 1, 1)))
        await db.commit()

        async def change(session, stream, titles):
            assert titles == ["Initial"]
            stream.title = "Corrected"
            return True

        monkeypatch.setattr(backfill, "sync_stream_participants_from_titles", change)
        assert await backfill.run(apply=False) == (1, 1)
        assert await db.scalar(select(Stream.title)) == "Initial"
        assert await backfill.run(apply=True) == (1, 1)
        assert await db.scalar(select(Stream.title)) == "Corrected"

        args = aggregate_streams.build_parser()
        assert await aggregate_streams.run(args.parse_args(["--drift"])) == 0
        assert await aggregate_streams.run(args.parse_args(["--all"])) == 0
        assert await aggregate_streams.run(args.parse_args(["--stream", "1"])) == 0
        monkeypatch.setattr(aggregate_streams, "try_catalog_import", AsyncMock(return_value=False))
        assert await aggregate_streams.run(args.parse_args(["--all"])) == 1
        assert await aggregate_streams.run(args.parse_args(["--stream", "1"])) == 1
        jobs = AsyncMock(return_value=2)
        monkeypatch.setattr(aggregate_streams.aggregation_jobs, "process_due_jobs_once", jobs)
        assert await aggregate_streams.run(args.parse_args(["--due", "--limit", "2"])) == 0
        jobs.assert_awaited_once_with(limit=2)
