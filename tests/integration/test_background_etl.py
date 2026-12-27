"""Real PostgreSQL, fake providers. No long transactions during remote calls."""
import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy import event, select, update

from database.models import (
    CatalogImportLease, Game, GameMetadataHLTB, GameMetadataIGDB, GameStats, StatsChangeBatch, Stream, StreamGame,
    StreamRuntimeSession, StreamStatsJob, Tag, game_tags,
)
from pipeline.ingest.twitchtracker_parser import (
    StreamGameEntry, StreamPageData, TwitchTrackerGameRow, TwitchTrackerStreamRow,
)
from pipeline.load import load_game_meta, load_game_stats
from pipeline.orchestrator import (
    aggregate_streams, catalog_import, catalog_enrichment as enrich, import_json_to_db as legacy,
    parse_twitchtracker as tracker, update_upcoming_release_dates as dates,
)
from runtime import aggregation_jobs as jobs

START = datetime(2025, 1, 1)


def assert_pool_free(sessions):
    assert sessions.kw["bind"].sync_engine.pool.checkedout() == 0


@pytest.fixture
def providers(pg_sessions, monkeypatch):
    def hltb(name, **kwargs):
        assert_pool_free(pg_sessions)
        return SimpleNamespace(hltb_hours=12, matched_name=name, similarity=1)

    async def igdb(name):
        assert_pool_free(pg_sessions)
        return SimpleNamespace(steam_url="https://example.invalid", description_short="New", genres_text="Puzzle",
                               source_payload='{"genres":[{"name":"Puzzle"}]}')

    monkeypatch.setattr(enrich, "search_best", hltb)
    monkeypatch.setattr(enrich, "fetch_igdb_metadata", igdb)
    monkeypatch.setattr("services.token_service.ensure_valid_token", AsyncMock(return_value="fixture"))
    monkeypatch.setattr(tracker.settings, "TWITCH_ACCESS_TOKEN", "")
    monkeypatch.setattr(tracker.settings, "CLIENT_ID", "")
    monkeypatch.setattr(tracker.settings, "TWITCHTRACKER_IMPORT_ENABLED", True)


@pytest.mark.parametrize("source", ["json", "pages"])
async def test_import_has_no_db_connection_during_lookup(pg_sessions, providers, monkeypatch, tmp_path, source):
    async with pg_sessions() as db:
        db.add(Tag(name="Puzzle", tag_type="genre"))
        await db.commit()

    if source == "json":
        row = TwitchTrackerStreamRow(START, 1, 10, 20, 1, 100, "Title", ["Example"])
        game = TwitchTrackerGameRow("Example", 1, 1, 10, 20, 1, START)
        monkeypatch.setattr(legacy, "_default_project_root", lambda: tmp_path)
        monkeypatch.setattr(legacy, "load_streams_json", lambda _: [row])
        monkeypatch.setattr(legacy, "load_games_json", lambda _: [game])

        async def vods():
            assert_pool_free(pg_sessions)
            return []

        monkeypatch.setattr(legacy, "_fetch_vods", vods)
        assert await legacy.run() == 0
    else:
        page = StreamPageData(START, START, START + timedelta(hours=1), 60, 10, 20, 1, [],
                              [StreamGameEntry("Example", None, 10, 20, 60, 1)])
        monkeypatch.setattr(tracker, "_find_stream_pages", lambda _: [tmp_path / "fixture.html"])
        monkeypatch.setattr(tracker, "parse_stream_page_html", lambda _: page)
        assert await tracker.run() == 0
    async with pg_sessions() as db:
        assert (await db.scalar(select(GameMetadataIGDB))).steam_url == "https://example.invalid"
        assert (await db.scalar(select(GameMetadataHLTB))).hltb_all_styles == 12
        assert await db.scalar(select(game_tags.c.tag_id))
        assert await db.scalar(select(GameStats.game_id))


async def test_editor_wins_during_enrichment(pg_sessions, providers):
    async with pg_sessions() as db:
        game = Game(name="Example")
        db.add(game)
        await db.flush()
        db.add(GameMetadataIGDB(game_id=game.id, igdb_id="99", description_en="Old"))
        await db.commit()
    pending = await enrich.prepare(["Example"])
    async with pg_sessions() as editor:
        (await editor.get(GameMetadataIGDB, game.id)).description_en = "Manual"
        editor.add(GameMetadataHLTB(game_id=game.id, hltb_all_styles=40))
        await editor.commit()
    async with pg_sessions() as loader:
        assert await pending.apply(loader, {"Example": game}, {game.id}) == (0, 0, 1, 1)
        assert (await loader.get(GameMetadataIGDB, game.id)).description_en == "Manual"
        assert (await loader.get(GameMetadataHLTB, game.id)).hltb_all_styles == 40


async def test_release_refresh_ignores_remapped_game(pg_sessions, monkeypatch):
    initial = datetime(2090, 1, 1)
    async with pg_sessions() as db:
        a, b = Game(name="First"), Game(name="Second")
        db.add_all([a, b])
        await db.flush()
        for game in (a, b):
            db.add(GameMetadataIGDB(game_id=game.id, igdb_id=str(game.id), release_date=initial))
        await db.commit()

    async def fetch(ids):
        assert_pool_free(pg_sessions)
        async with pg_sessions() as editor:
            (await editor.get(GameMetadataIGDB, b.id)).igdb_id = "999"
            await editor.commit()
        return [{"id": key, "first_release_date": 1893456000, "name": "Updated"} for key in ids]

    monkeypatch.setattr(dates, "fetch_games_by_ids", fetch)
    monkeypatch.setattr(dates, "get_logger", lambda *_: Mock())
    await dates._run()
    async with pg_sessions() as db:
        assert (await db.get(GameMetadataIGDB, a.id)).release_date == datetime(2030, 1, 1)
        assert (await db.get(GameMetadataIGDB, b.id)).release_date == initial


async def test_scheduled_release_refresh_checks_recently_passed_dates(pg_sessions, monkeypatch):
    async with pg_sessions() as db:
        recent, old = Game(name="Recently due"), Game(name="Long released")
        db.add_all([recent, old])
        await db.flush()
        db.add_all([
            GameMetadataIGDB(game_id=recent.id, igdb_id="1", release_date=datetime(2026, 12, 17)),
            GameMetadataIGDB(game_id=old.id, igdb_id="2", release_date=datetime(2026, 10, 1)),
        ])
        await db.commit()
    fetch = AsyncMock(return_value=[{"id": 1, "name": "Recently due", "first_release_date": 1893456000}])
    monkeypatch.setattr(dates, "fetch_games_by_ids", fetch)
    monkeypatch.setattr(dates, "utc_now_naive", lambda: datetime(2026, 12, 27))
    await dates._run(scheduled=True)
    fetch.assert_awaited_once_with(["1"], strict=True)
    async with pg_sessions() as db:
        assert (await db.get(GameMetadataIGDB, recent.id)).release_date == datetime(2030, 1, 1)
        assert (await db.get(GameMetadataIGDB, old.id)).release_date == datetime(2026, 10, 1)


async def seed_job(sessions):
    async with sessions() as db:
        game, stream = Game(name="Game"), Stream(external_id="1", started_at=START)
        db.add_all([game, stream])
        await db.flush()
        runtime = StreamRuntimeSession(stream_id=stream.id, started_at=START, twitch_stream_id="1", status="finalized")
        db.add_all([runtime, StreamGame(stream_id=stream.id, game_id=game.id, position=0,
                                        duration_minutes=25, avg_viewers=20, peak_viewers=42)])
        await db.flush()
        job = StreamStatsJob(stream_id=stream.id, stream_session_id=runtime.id, check_at=START)
        db.add(job)
        await db.commit()
        return job.id


async def test_aggregation_and_import_contend_without_spending_attempts(pg_sessions):
    job_id = await seed_job(pg_sessions)
    async with pg_sessions() as loader:
        assert await load_game_meta.try_catalog_import(loader)
        assert await jobs.process_due_jobs_once() == 0
        assert await aggregate_streams.run(aggregate_streams.build_parser().parse_args(["--all"])) == 1
        assert (await loader.get(StreamStatsJob, job_id)).attempts == 0
    assert sum(await asyncio.gather(jobs.process_due_jobs_once(), jobs.process_due_jobs_once())) == 1
    async with pg_sessions() as db:
        job = await db.get(StreamStatsJob, job_id)
        assert (job.status, job.attempts) == ("done", 1)
        assert (await db.scalar(select(GameStats))).duration_minutes == 25
        assert (await db.scalars(select(StatsChangeBatch))).one().source == "runtime"


@pytest.mark.parametrize("cancel", [True, False])
async def test_interrupted_aggregation_rolls_back_all_changes(pg_sessions, monkeypatch, cancel):
    job_id = await seed_job(pg_sessions)
    original = jobs.process_job

    async def interrupt(session, job):
        await original(session, job)
        if cancel:
            raise asyncio.CancelledError
        raise RuntimeError("failed before commit")

    monkeypatch.setattr(jobs, "process_job", interrupt)
    monkeypatch.setattr(jobs, "logger", Mock())
    if cancel:
        with pytest.raises(asyncio.CancelledError):
            await jobs.process_due_jobs_once()
    else:
        assert await jobs.process_due_jobs_once() == 0
    async with pg_sessions() as db:
        job = await db.get(StreamStatsJob, job_id)
        assert (job.status, job.attempts, job.locked_by) == ("pending", int(not cancel), None)
        assert await db.scalar(select(GameStats)) is None
        assert await db.scalar(select(StatsChangeBatch)) is None
        assert (await db.get(StreamRuntimeSession, job.stream_session_id)).status == "finalized"


async def test_tracker_game_stats_reads_are_batched(pg_session):
    games = {str(i): Game(name=str(i)) for i in range(100)}
    pg_session.add_all(games.values())
    await pg_session.flush()
    rows = [TwitchTrackerGameRow(name, 1, 1, 10, 20, 1, START) for name in games]
    reads = []

    def count(conn, cursor, statement, *args):
        if statement.startswith("SELECT"):
            reads.append(1)

    engine = pg_session.get_bind()
    event.listen(engine, "before_cursor_execute", count)
    try:
        assert (await load_game_stats.sync_game_stats(pg_session, rows, games)).added == 100
        assert len(reads) == 3
    finally:
        event.remove(engine, "before_cursor_execute", count)


async def test_only_one_import_fetches_and_cancellation_releases(pg_sessions):
    fetching = asyncio.Event()

    async def fetch(reservation):
        fetching.set()
        await asyncio.Event().wait()

    owner = asyncio.create_task(catalog_import.run_import(fetch))
    contender = AsyncMock(return_value=0)
    try:
        await asyncio.wait_for(fetching.wait(), timeout=5)
        assert_pool_free(pg_sessions)
        assert await catalog_import.run_import(contender) == 1
        contender.assert_not_awaited()
    finally:
        owner.cancel()
        with pytest.raises(asyncio.CancelledError):
            await owner
    assert await catalog_import.run_import(contender) == 0


async def test_expired_import_cannot_write_or_release_successor(pg_sessions):
    first = catalog_import.Reservation()
    assert await first.acquire()
    first.renew_at = 0
    await first.renew_if_due()
    async with pg_sessions() as db:
        await db.execute(update(CatalogImportLease).values(expires_at=START))
        await db.commit()
    second = catalog_import.Reservation()
    assert await second.acquire()
    async with pg_sessions() as db:
        with pytest.raises(catalog_import.ImportExpired):
            await first.begin_write(db)
    await first.release()
    async with pg_sessions() as db:
        assert await second.begin_write(db)
    await second.release()


async def test_hltb_canonical_fallback_and_remote_enrichment_release_connection(pg_sessions, monkeypatch):
    from services import hltb_service as hltb

    async with pg_sessions() as db:
        first, second, target = Game(name="Unravel II"), Game(name="Unravel Two"), Game(name="Hades")
        db.add_all([first, second, target])
        await db.flush()
        db.add(GameMetadataHLTB(game_id=second.id, hltb_id="11", hltb_main_story=10))
        await db.commit()
    match = await hltb._find_game("UNRAVEL 2")
    assert match.id == second.id and match.hltb_metadata.hltb_main_story == 10
    connections = []

    async def search(name):
        connections.append(pg_sessions.kw["bind"].sync_engine.pool.checkedout())
        return SimpleNamespace(game_name=name, game_id=42, main_story=12, main_extra=18,
                               completionist=25, all_styles=16, coop_time=None, mp_time=None,
                               review_score=None), True

    async def metadata(name):
        connections.append(pg_sessions.kw["bind"].sync_engine.pool.checkedout())
        return SimpleNamespace(source_game_id=77, title=name, release_date=None, steam_url=None,
                               description_short="summary", cover_url=None, source_payload=None)

    monkeypatch.setattr(hltb, "_search_hltb_with_retries", search)
    monkeypatch.setattr(hltb, "fetch_igdb_metadata", metadata)
    assert "Hades" in await hltb.get_hltb_info("Hades")
    assert connections == [0, 0]
    async with pg_sessions() as db:
        assert (await db.get(GameMetadataHLTB, target.id)).hltb_id == "42"
        assert (await db.get(GameMetadataIGDB, target.id)).igdb_id == "77"


async def test_wishlist_does_not_hold_connection_or_lose_good_entries(pg_sessions, monkeypatch, tmp_path):
    from pipeline.orchestrator import sync_wishlist as wishlist
    from pipeline.ingest.igdb_api import _metadata_from_payload

    path = tmp_path / "wishlist.html"
    path.write_text("".join(
        f'<a class="I8vuMMV-osE-" href="https://store.steampowered.com/app/{number}/">{name}</a>'
        for number, name in enumerate(("Alpha", "Beta", "Gamma"), 1)
    ), encoding="utf8")
    monkeypatch.setattr(wishlist, "WISHLIST_HTML_PATH", path)
    observed = []
    fail = True

    async def lookup(name):
        observed.append((name, pg_sessions.kw["bind"].sync_engine.pool.checkedout()))
        number = {"Alpha": 1, "Beta": 2, "Gamma": 3}[name]
        return _metadata_from_payload({
            "id": number, "name": name,
            "websites": [{"url": f"https://store.steampowered.com/app/{number}/"}],
        })

    async def note(session, game_id):
        if fail and (await session.get(Game, game_id)).name == "Beta":
            raise ValueError("simulated write failure")

    monkeypatch.setattr(wishlist, "fetch_recommendation_metadata", lookup)
    monkeypatch.setattr(wishlist, "add_upcoming_release_note", note)
    assert await wishlist._sync_all() == 1
    assert observed == [("Alpha", 0), ("Beta", 0), ("Gamma", 0)]
    async with pg_sessions() as db:
        assert set(await db.scalars(select(Game.name))) == {"Alpha", "Gamma"}
    fail = False
    observed.clear()
    assert await wishlist._sync_all() == 0
    assert observed == [("Beta", 0)]


async def test_recommendation_igdb_without_db_connection(pg_sessions, monkeypatch):
    from services import recommendations_service as rec

    async def lookup(query):
        assert_pool_free(pg_sessions)
        return None

    monkeypatch.setattr(rec, "_user_is_banned", AsyncMock(return_value=False))
    monkeypatch.setattr(rec, "_find_streamed_game_match", AsyncMock(return_value=None))
    monkeypatch.setattr(rec, "fetch_recommendation_metadata", lookup)
    result = await rec.recommend_game("Unlisted", "viewer", "Viewer")
    assert result.outcome == "not_found"
