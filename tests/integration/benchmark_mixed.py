"""Opt-in load test. Install psutil and set TEST_PG_BIN for a disposable cluster.

Run with pytest -s or python -m tests.integration.benchmark_mixed --single-cpu.
Only imports the bot, runs service lookups and uses ASGI without lifespan.
"""
import asyncio
import json
import math
import os
import sys
from collections import Counter
from contextlib import AsyncExitStack
from time import perf_counter, process_time

ROLES = ("bot", "api", "etl")
DURATION = 8


def p95(times):
    return round(sorted(times)[math.ceil(len(times) * 0.95) - 1] * 1000, 1)


async def workload(role, stack):
    if role == "api":
        import logging
        import httpx
        from backend.app import create_app

        client = await stack.enter_async_context(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app()), base_url="http://benchmark",
        ))

        logging.getLogger('httpx').setLevel(logging.WARNING)

        async def page(i):
            response = await client.get("/api/v1/games", params={"offset": (i % 20) * 100})
            response.raise_for_status()
            assert len(response.json()["items"]) == 100

        return page, 6, 0.5

    if role == "bot":
        # Account for the bot's imports without constructing clients or starting transports.
        import core.bot  # noqa: F401
        from services.games_service import build_game_response
        from services.streams_service import build_stream_response

        async def chat(i):
            if i % 4 == 3:
                assert await build_stream_response("31.12.25")
            else:
                title = f"Game {1 + i * 17 % 3000}"
                assert title in await build_game_response(title)

        return chat, 2, 1.0

    from dataclasses import replace
    from datetime import datetime, timedelta
    from sqlalchemy import select
    from database.db import AsyncSessionLocal
    from database.models import Game
    from pipeline.ingest.twitchtracker_parser import TwitchTrackerStreamRow
    from pipeline.load.load_streams import sync_streams

    rows = [
        TwitchTrackerStreamRow(datetime(2024, 1, 1) + timedelta(days=i), 1, 10, 20, 1, 120,
                               "Title", [f"Game {1 + i % 50}"])
        for i in range(250)
    ]

    async def refresh(i):
        async with AsyncSessionLocal.begin() as session:
            games = await session.scalars(select(Game))
            batch = [replace(row, avg_viewers=10 + i % 2) if j % 10 == 0 else row
                     for j, row in enumerate(rows)]
            changes = await sync_streams(session, batch, {g.name: g for g in games},
                                         sync_participants_from_title=True)
            if i:
                assert changes.updated == 25 and changes.unchanged == 225

    return refresh, 1, 1.0


async def worker(role):
    from database.db import async_engine
    from sqlalchemy import event

    peak = 0

    @event.listens_for(async_engine.sync_engine, "checkout")
    def checkout(*args):
        nonlocal peak
        peak = max(peak, async_engine.pool.checkedout())

    async with AsyncExitStack() as stack:
        stack.push_async_callback(async_engine.dispose)
        action, concurrency, period = await workload(role, stack)
        await action(0)
        print("BENCH", os.getpid(), flush=True)
        while line := sys.stdin.readline():
            duration, scale = map(int, line.split())
            users = concurrency * scale if role != "etl" else 1
            interval = period / scale if role == "etl" else period
            peak = 0
            samples = []
            lag = []
            start = perf_counter()
            cpu = process_time()

            async def user(index):
                for tick in range(int(duration / interval)):
                    due = start + tick * interval
                    await asyncio.sleep(max(0, due - perf_counter()))
                    before = perf_counter()
                    lag.append(before - due)
                    await action(tick * users + index)
                    samples.append(perf_counter() - before)

            await asyncio.gather(*(user(i) for i in range(users)))
            assert async_engine.pool.checkedout() == 0
            report = dict(n=len(samples), p95_ms=p95(samples), lag_ms=p95(lag),
                          cpu_s=round(process_time() - cpu, 3), pool=peak)
            print("BENCH", json.dumps(report), flush=True)


async def receive(proc):
    while line := await proc.stdout.readline():
        if line.startswith(b"BENCH "):
            return line[6:].strip()
    raise RuntimeError("Benchmark worker exited early")


async def stop(proc):
    proc.stdin.close()
    try:
        await asyncio.wait_for(proc.wait(), timeout=5)
    except TimeoutError:
        proc.kill()
        await proc.wait()


async def measure(observer, server, workers, roles, scale=1):
    import psutil

    apps = {key: psutil.Process(workers[key].worker_pid) for key in ROLES}
    high = Counter()
    base = {}
    used = {}
    cpu_samples = []

    async def sample():
        rows = await observer.fetch("""
            SELECT state, wait_event_type FROM pg_stat_activity
            WHERE datname=current_database() AND pid<>pg_backend_pid() AND backend_type='client backend'
        """)
        counts = Counter(sessions=len(rows), active=sum(r["state"] == "active" for r in rows),
                         idle_tx=sum(r["state"].startswith("idle in transaction") for r in rows),
                         locks=sum(r["wait_event_type"] == "Lock" for r in rows))
        processes = list(apps.items()) + [("pg", p) for p in [server, *server.children()]]
        for label, proc in processes:
            try:
                mem = proc.memory_info()
                counts[label] += getattr(mem, "private", mem.rss)
                times = proc.cpu_times()
                value = times.system + times.user
                used[label, proc.pid] = value - base.setdefault((label, proc.pid), value if not cpu_samples else 0)
            except psutil.NoSuchProcess:
                continue
        cpu_samples.append((perf_counter(), sum(used.values())))
        counts["combined"] = sum(counts[k] for k in (*ROLES, "pg"))
        for key, value in counts.items():
            high[key] = max(high[key], value)

    await sample()
    start = perf_counter()
    for key in roles:
        workers[key].stdin.write(f"{DURATION} {scale}\n".encode())
    results = asyncio.gather(*(receive(workers[key]) for key in roles))
    while not results.done() or perf_counter() - start < DURATION:
        await sample()
        await asyncio.sleep(0.05)
    await sample()
    assert not await observer.fetchval("""
        SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()
        AND pid<>pg_backend_pid() AND xact_start IS NOT NULL
    """)
    elapsed = perf_counter() - start
    stats = {k: json.loads(v) for k, v in zip(roles, await results)}
    pg_cpu = sum(cpu for (label, _), cpu in used.items() if label == "pg")
    total_cpu = sum(v["cpu_s"] for v in stats.values()) + pg_cpu
    peak = max((b - a) / (t2 - t1) for t1, a in cpu_samples for t2, b in cpu_samples if t2 - t1 >= 1)
    memory = {k: round(high.pop(k) / 2**20, 1) for k in (*ROLES, "pg", "combined")}
    print("LOAD", json.dumps(dict(scale=scale, stats=stats, seconds=round(elapsed, 2), pg_cpu=round(pg_cpu, 2), peak=round(peak, 3),
          cores=round(total_cpu / elapsed, 3), mib=memory, pg=high)), flush=True)


async def test_mixed(pg_sessions):
    import asyncpg
    import psutil
    from sqlalchemy import text
    from .benchmark_games import seed

    url = pg_sessions.kw["bind"].url
    assert url.host == "127.0.0.1" and url.database.startswith("case_")
    async with pg_sessions() as db:
        await seed(db, 3000)
        for table in ("streams", "games"):
            await db.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}','id'), max(id)) FROM {table}"))
        await db.commit()
    await pg_sessions.kw["bind"].dispose()
    env = dict(os.environ, DATABASE_URL=url.render_as_string(hide_password=False),
               TELEGRAM_ENABLED="false", TELEGRAM_BOT_TOKEN="", TELEGRAM_CHANNEL_ID="",
               SHEETS_STREAMER_ID="99999", PYTHON_DOTENV_DISABLED="1")
    async with AsyncExitStack() as stack, asyncio.timeout(180):
        observer = await asyncpg.connect(url.set(drivername="postgresql").render_as_string(hide_password=False))
        stack.push_async_callback(observer.close)
        server = psutil.Process(observer.get_server_pid()).parent()
        workers = {}
        if hasattr(server, "cpu_affinity"):
            assert server.cpu_affinity() == psutil.Process().cpu_affinity()
            print("PostgreSQL CPUs:", server.cpu_affinity())
        for key in ("etl", "bot", "api"):
            proc = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "tests.integration.benchmark_mixed", key,
                env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            )
            workers[key] = proc
            stack.push_async_callback(stop, proc)
            proc.worker_pid = int(await receive(proc))
            if hasattr(server, "cpu_affinity"):
                assert psutil.Process(proc.worker_pid).cpu_affinity() == server.cpu_affinity()
        print("Memory:", "private bytes" if sys.platform == "win32" else "RSS (shared pages counted repeatedly)")
        for roles in [("bot",), ("api",), ("etl",), ROLES]:
            await measure(observer, server, workers, roles)
        await measure(observer, server, workers, ROLES, scale=2)
        await measure(observer, server, workers, ROLES)


if __name__ == "__main__":
    if sys.argv[1:] in (["--single-cpu"], ["--two-cpus"]):
        import psutil
        import pytest

        runner = psutil.Process()
        available = runner.cpu_affinity()
        selected = available[:1]
        if sys.argv[1] == "--two-cpus":
            if len(available) < 2:
                raise SystemExit("Two logical CPUs required")
            selected.append(available[2] if len(available) > 2 else available[1])
        runner.cpu_affinity(selected)
        raise SystemExit(pytest.main([__file__, "-s", "-q", "--tb=short"]))
    if len(sys.argv) != 2 or sys.argv[1] not in ROLES:
        raise SystemExit("Use pytest, --single-cpu or --two-cpus")
    from sqlalchemy.engine import make_url

    target = make_url(os.environ["DATABASE_URL"])
    if target.host != "127.0.0.1" or not target.database.startswith("case_") or target.username != "tester":
        raise SystemExit("Expected isolated test cluster")
    asyncio.run(worker(sys.argv[1]))
