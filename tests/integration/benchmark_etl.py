"""Opt-in PostgreSQL benchmark: pytest tests/integration/benchmark_etl.py -s -q."""
from datetime import datetime, timedelta
from statistics import median
from time import perf_counter

from sqlalchemy import event

from database.models import Game, Tag, game_tags
from pipeline.ingest.twitchtracker_parser import TwitchTrackerStreamRow
from pipeline.load.load_streams import sync_streams


async def test_repeated_stream_import(pg_session):
    db = pg_session
    cache = {str(i): Game(name=str(i)) for i in range(50)}
    tag = Tag(name="Benchmark", tag_type="genre")
    db.add_all([*cache.values(), tag])
    await db.flush()
    await db.execute(game_tags.insert(), [{"game_id": g.id, "tag_id": tag.id} for g in cache.values()])
    rows = [
        TwitchTrackerStreamRow(datetime(2025, 1, 1) + timedelta(days=i), 1, 10, 20, 1, 120,
                               "IRL" if i % 10 == 0 else "Title", [str(i % 50)])
        for i in range(250)
    ]
    await sync_streams(db, rows, cache, sync_participants_from_title=True)
    await db.commit()
    counts, times = [], []

    def count(*args):
        counts[-1] += 1

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", count)
    try:
        for _ in range(4):
            counts.append(0)
            start = perf_counter()
            stats = await sync_streams(db, rows, cache, sync_participants_from_title=True)
            times.append((perf_counter() - start) * 1000)
            assert stats.unchanged == len(rows)
            await db.commit()
    finally:
        event.remove(engine, "before_cursor_execute", count)
    print(f"ETL 250 streams: median={median(times[1:]):.1f} ms, statements={counts[1:]}")
