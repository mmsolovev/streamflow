"""Opt-in: python -m pytest tests/integration/benchmark_games.py -s -q (TEST_PG_BIN)."""
import asyncio
import json
from math import ceil
from time import perf_counter

import pytest
from sqlalchemy import event, text

from backend.repositories.games import list_games
from backend.catalog_load import shared_page
from backend.repositories.list_query import ListQuery


async def seed(db, size):
    statements = [
        "INSERT INTO users(id, twitch_user_id) VALUES (99999, 'bench')",
        "INSERT INTO games(id,name) SELECT i,'Game '||i FROM generate_series(1,:n) i",
        """INSERT INTO game_stats(game_id,duration_minutes,last_stream,synced_at)
           SELECT id, (id*37)%1200, timestamp '2026-01-01' - (id%365)*interval '1 day', now() FROM games""",
        """INSERT INTO streams(id,external_id,started_at)
           SELECT id,'s'||id, timestamp '2026-01-01' - id*interval '1 hour' FROM games""",
        """INSERT INTO stream_games(stream_id,game_id,position)
           SELECT 1+(id+j)%:n,id,j FROM games CROSS JOIN LATERAL generate_series(0,id%7) j""",
        """INSERT INTO streamer_games(streamer_id,game_id,liked,completed)
           SELECT 99999,id,id%4=0,id%3=0 FROM games WHERE id%2=0""",
        """INSERT INTO tags(name,tag_type) SELECT 'bench'||i,'genre' FROM generate_series(0,9) i""",
        """INSERT INTO game_tags(game_id,tag_id)
           SELECT g.id,t.id FROM games g JOIN tags t ON t.name='bench'||(g.id%10)""",
        "INSERT INTO game_metadata_hltb(game_id,hltb_all_styles) SELECT id,id%50 FROM games WHERE id%3=0",
        "ANALYZE",
    ]
    for sql in statements:
        await db.execute(text(sql), {"n": size})
    await db.commit()


def report(size, label, samples):
    ordered = sorted(samples)
    median, tail = [ordered[ceil(p * len(samples)) - 1] * 1000 for p in (0.5, 0.95)]
    print(f"BENCH {size} {label} p50={median:.2f} p95={tail:.2f} ms", flush=True)


def plan_nodes(plan):
    yield plan
    for child in plan.get("Plans", []):
        yield from plan_nodes(child)


@pytest.mark.parametrize("size", [1000, 10000])
async def test_catalog(pg_sessions, size):
    async with pg_sessions() as db:
        await seed(db, size)
    engine = pg_sessions.kw["bind"].sync_engine

    def explain(conn, cursor, sql, params, context, many):
        if not sql.lstrip().upper().startswith(("SELECT", "WITH")):
            return
        cursor.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, params)
        result = cursor.fetchone()[0]
        plan = (json.loads(result) if isinstance(result, str) else result)[0]["Plan"]
        nodes = sorted(plan_nodes(plan), key=lambda n: n["Actual Total Time"] * n["Actual Loops"], reverse=True)
        print("PLAN", round(plan["Actual Total Time"], 2), "hits", plan["Shared Hit Blocks"],
              "temp", plan["Temp Written Blocks"], [n["Node Type"] for n in nodes[:5]])

    async def read(search=None, filters=(), offset=0):
        start = perf_counter()
        async with pg_sessions() as db:
            rows, total, all_count, _ = await list_games(
                db, streamer_id=99999, limit=100, offset=offset,
                query=ListQuery(search=search, filters=list(filters), direction="desc"),
            )
            assert all_count == size and len(rows) == min(100, max(total - offset, 0))
        return perf_counter() - start

    for label, args in [
        ("first", {}), ("deep", {"offset": size - 100}), ("search", {"search": "Game 32"}),
        ("tags", {"filters": ["tag:bench3", "tag:bench7"]}),
        ("liked", {"filters": ["liked"]}), ("empty", {"search": "absent"}),
    ]:
        for _ in range(3):
            await read(**args)
        report(size, label, [await read(**args) for _ in range(20)])
        event.listen(engine, "before_cursor_execute", explain)
        try:
            await read(**args)
        finally:
            event.remove(engine, "before_cursor_execute", explain)

    async def writer(key):
        async with pg_sessions() as db:
            await db.execute(text("UPDATE game_stats SET duration_minutes=duration_minutes+1 WHERE game_id=:key"),
                             {"key": key})
            await db.commit()

    samples = []
    for i in range(6):
        times = await asyncio.gather(*(read() for _ in range(6)), writer(1), writer(2))
        if i:
            samples.extend(times[:6])
    report(size, "6read+2write", samples)

    async def shared_read():
        start = perf_counter()
        await shared_page(("list", 99999), read)
        return perf_counter() - start

    samples = []
    for i in range(6):
        times = await asyncio.gather(*(shared_read() for _ in range(6)), writer(1), writer(2))
        if i:
            samples.extend(times[:6])
    report(size, "6shared+2write", samples)
