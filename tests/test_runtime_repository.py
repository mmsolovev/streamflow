from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from utils.time_utils import utc_now_naive
from database.models import Stream, StreamRuntimeSession, StreamStatsJob
from runtime import repository
from runtime import metrics as runtime_metrics


class FakeResult:
    def __init__(self, *, rows=(), scalar=None):
        self.rows = list(rows)
        self.scalar = scalar

    def scalars(self):
        return self

    def first(self):
        return self.rows[0] if self.rows else None

    def all(self):
        return self.rows

    def scalar_one(self):
        return self.scalar

    def scalar_one_or_none(self):
        return self.scalar


class FakeSession:
    def __init__(self, results=()):
        self.results = iter(results)
        self.statements = []
        self.added = []
        self.flushed = 0
        self.committed = 0

    async def execute(self, statement, *_args, **_kwargs):
        self.statements.append(statement)
        return next(self.results, FakeResult())

    async def flush(self):
        self.flushed += 1
        for value in self.added:
            if getattr(value, "id", None) is None:
                value.id = 99

    async def commit(self):
        self.committed += 1

    async def get(self, model, key):
        return None

    def add(self, value):
        self.added.append(value)


def test_repository_time_helpers_normalize_aware_values_and_bucket_start():
    aware = datetime(2026, 12, 1, 21, 17, tzinfo=timezone(timedelta(hours=3)))
    naive = repository.to_naive_utc(aware)

    assert naive == datetime(2026, 12, 1, 18, 17)
    assert repository.to_naive_utc(None) is None
    assert repository.iso_utc(naive) == "2026-12-01T18:17:00+00:00"
    assert repository.iso_utc(None) is None
    assert repository._floor_bucket(datetime(2026, 12, 1, 18, 19, 59)) == datetime(2026, 12, 1, 18, 10)


@pytest.mark.asyncio
async def test_resolve_stream_returns_exact_external_id_match():
    stream = SimpleNamespace(id=1, external_id="broadcast", title="Existing")
    session = FakeSession([FakeResult(rows=[stream])])

    result = await repository.resolve_stream(
        session,
        twitch_stream_id="broadcast",
        started_at=datetime(2026, 12, 1),
        title="New title",
    )

    assert result is stream
    assert stream.title == "Existing"
    assert len(session.statements) == 1


@pytest.mark.asyncio
async def test_resolve_stream_attaches_external_id_to_twitchtracker_row():
    stream = SimpleNamespace(id=2, external_id=None, title=None, updated_at=None)
    session = FakeSession([FakeResult(rows=[]), FakeResult(rows=[stream])])

    result = await repository.resolve_stream(
        session,
        twitch_stream_id="broadcast",
        started_at=datetime(2026, 12, 1),
        title="Runtime title",
    )

    assert result is stream
    assert stream.external_id == "broadcast"
    assert stream.title == "Runtime title"
    assert stream.updated_at is not None


@pytest.mark.asyncio
async def test_resolve_stream_reuses_nearby_reconnect_or_creates_new_row():
    previous = SimpleNamespace(
        id=3,
        external_id="old",
        started_at=datetime(2026, 12, 1, 19, 30),
        ended_at=datetime(2026, 12, 1, 20, 1),
    )
    reconnect_session = FakeSession([FakeResult(rows=[]), FakeResult(rows=[previous])])
    assert await repository.resolve_stream(
        reconnect_session,
        twitch_stream_id="new",
        started_at=datetime(2026, 12, 1, 20, 2),
    ) is previous

    create_session = FakeSession(
        [FakeResult(rows=[]), FakeResult(rows=[]), FakeResult(rows=[])]
    )
    created = await repository.resolve_stream(
        create_session,
        twitch_stream_id="brand-new",
        started_at=datetime(2026, 12, 1, 23),
        title="New stream",
    )
    assert created.external_id == "brand-new"
    assert created.title == "New stream"
    assert created.id == 99
    assert create_session.flushed == 1


@pytest.mark.asyncio
async def test_claim_session_creates_and_reopens_session():
    stream = SimpleNamespace(id=10)
    session = FakeSession([FakeResult(scalar=None)])

    created = await repository.claim_session(
        session,
        stream=stream,
        twitch_stream_id="broadcast",
        started_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
        broadcaster_id=42,
    )

    assert created.status == "collecting"
    assert created.stream_id == 10
    assert created.started_at == datetime(2026, 12, 1)
    assert created.id == 99

    existing = SimpleNamespace(
        id=9,
        stream_id=10,
        status="finalized",
        ended_at=datetime(2026, 12, 1),
        finalized_at=datetime(2026, 12, 1),
        finalize_reason="offline",
        broadcaster_id=None,
    )
    reopen_db = FakeSession([FakeResult(scalar=existing), FakeResult()])
    reopened = await repository.claim_session(
        reopen_db,
        stream=stream,
        twitch_stream_id="new-broadcast",
        started_at=datetime(2026, 12, 1, 1),
        broadcaster_id=42,
    )
    assert reopened is existing
    assert existing.status == "collecting"
    assert existing.ended_at is None
    assert existing.finalized_at is None
    assert existing.finalize_reason is None
    assert existing.broadcaster_id == 42


@pytest.mark.asyncio
async def test_reopen_session_for_reconnect_checks_window_and_cancels_jobs():
    same = SimpleNamespace(twitch_stream_id="same")
    assert await repository.reopen_session_for_reconnect(
        FakeSession(), same, twitch_stream_id="same"
    ) is True

    old = SimpleNamespace(
        id=2,
        twitch_stream_id="old",
        ended_at=datetime(2020, 1, 1),
        last_sample_at=None,
        started_at=datetime(2020, 1, 1),
    )
    assert await repository.reopen_session_for_reconnect(
        FakeSession(), old, twitch_stream_id="new"
    ) is False

    recent = SimpleNamespace(
        id=2,
        twitch_stream_id="old",
        ended_at=utc_now_naive(),
        last_sample_at=None,
        started_at=utc_now_naive(),
        status="finalized",
        finalized_at=utc_now_naive(),
        finalize_reason="offline",
    )
    session = FakeSession([FakeResult()])
    result = await repository.reopen_session_for_reconnect(
        session, recent, twitch_stream_id="new"
    )
    assert result is True
    assert recent.status == "collecting"
    assert recent.twitch_stream_id == "new"
    assert recent.ended_at is None
    assert len(session.statements) == 1


@pytest.mark.asyncio
async def test_insert_sample_is_idempotent_and_updates_session_on_insert(monkeypatch):
    session_row = SimpleNamespace(
        id=5,
        stream_id=10,
        samples_count=3,
        last_sample_at=None,
        updated_at=None,
    )
    duplicate_db = FakeSession([FakeResult(scalar=None)])
    monkeypatch.setattr(repository, "upsert_bucket", AsyncMock())
    inserted = await repository.insert_sample(
        duplicate_db,
        session=session_row,
        sampled_at=datetime(2026, 12, 1, 21, tzinfo=timezone.utc),
        viewers=10,
        followers=None,
        title="title",
        category_name="Game",
        category_id="3",
        source="runtime",
    )
    assert inserted is False
    assert session_row.samples_count == 3

    session = FakeSession([FakeResult(scalar=22)])
    bucket = repository.upsert_bucket
    inserted = await repository.insert_sample(
        session,
        session=session_row,
        sampled_at=datetime(2026, 12, 1, 21, 1),
        viewers=11,
        followers=50,
        title="title",
        category_name="Game",
        category_id="3",
        source="runtime",
    )
    assert inserted is True
    assert session_row.samples_count == 4
    assert session_row.last_sample_at == datetime(2026, 12, 1, 21, 1)
    bucket.assert_awaited_once()
    assert session.flushed == 1


@pytest.mark.asyncio
async def test_latest_sample_values_and_load_samples():
    sample = SimpleNamespace(viewers=50, followers=20)
    session = FakeSession([FakeResult(scalar=sample), FakeResult(rows=[sample])])

    assert await repository.get_latest_sample_values(session, 10) == (50, 20)
    assert await repository.load_samples(session, 10) == [sample]

    empty = FakeSession([FakeResult(scalar=None)])
    assert await repository.get_latest_sample_values(empty, 10) == (None, None)


@pytest.mark.asyncio
async def test_upsert_bucket_writes_rollup_and_recalculates_derived_fields():
    session = FakeSession([FakeResult(), FakeResult()])
    runtime = SimpleNamespace(id=5, stream_id=10)

    await repository.upsert_bucket(
        session,
        session=runtime,
        sampled_at=datetime(2026, 12, 1, 21, 19, 30),
        viewers=40,
        followers=100,
    )

    assert len(session.statements) == 2
    insert_sql = str(session.statements[0].compile())
    assert "ON CONFLICT" in insert_sql.upper()
    assert session.statements[0].compile().params["bucket_start"] == datetime(2026, 12, 1, 21, 10)
    assert session.statements[0].compile().params["viewers_sum"] == 40
    assert "followers_gained" in str(session.statements[1])
    assert session.flushed == 1


@pytest.mark.asyncio
async def test_build_session_snapshot_maps_samples_and_current_state(monkeypatch):
    started = datetime(2026, 12, 1, 20)
    ended = datetime(2026, 12, 1, 20, 20)
    stream = SimpleNamespace(id=10, started_at=started, title="Original")
    samples = [
        SimpleNamespace(
            sampled_at=started,
            viewers=100,
            followers=20,
            title="Title A",
            category_name="Game A",
            category_id=1,
            viewers_source="runtime",
        ),
        SimpleNamespace(
            sampled_at=started + timedelta(minutes=10),
            viewers=None,
            followers=22,
            title="Title B",
            category_name="Game B",
            category_id=2,
            viewers_source="eventsub",
        ),
    ]
    session = FakeSession(
        [FakeResult(scalar=stream), FakeResult(rows=samples)]
    )
    runtime_session = SimpleNamespace(
        id=5,
        stream_id=10,
        twitch_stream_id="broadcast",
        broadcaster_id=77,
        status="collecting",
        started_at=started,
        ended_at=None,
        finalized_at=None,
        finalize_reason=None,
        samples_count=2,
        last_sample_at=samples[-1].sampled_at,
        created_at=started,
        updated_at=started,
    )

    snapshot = await repository.build_session_snapshot(
        session, runtime_session, ended_at=ended, status="completed"
    )

    assert snapshot["stream_id"] == "broadcast"
    assert snapshot["status"] == "completed"
    assert snapshot["duration_minutes"] == 20
    assert snapshot["title_start"] == "Title A"
    assert snapshot["title_current"] == "Title B"
    assert snapshot["category_name"] == "Game B"
    assert snapshot["metrics"]["viewer_samples"] == [
        {
            "viewer_count": 100,
            "sampled_at": "2026-12-01T20:00:00+00:00",
            "source": "runtime",
        }
    ]
    assert len(snapshot["metrics"]["follower_samples"]) == 2
    assert snapshot["game_segments"][0]["ended_at"] == "2026-12-01T20:10:00+00:00"
    assert snapshot["game_segments"][1]["ended_at"] == "2026-12-01T20:20:00+00:00"


@pytest.mark.asyncio
async def test_write_stream_games_skips_blank_entries_and_maps_optional_metrics(
    monkeypatch,
):
    game = SimpleNamespace(id=31)
    resolve = AsyncMock(return_value=game)
    monkeypatch.setattr(repository, "_resolve_game_for_category", resolve)
    session = FakeSession([FakeResult()])

    ids = await repository._write_stream_games(
        session,
        stream_id=10,
        games_summary=[
            {"category_name": "", "category_id": "0"},
            {
                "category_name": "Game",
                "category_id": "2",
                "started_at": "2026-12-01T20:00:00+00:00",
                "ended_at": "bad",
                "duration_minutes": 10.6,
                "avg_viewers": "5.5",
                "peak_viewers": 20,
                "followers_gained": 3,
            },
        ],
    )

    assert ids == [31]
    stream_game = session.added[0]
    assert stream_game.position == 1
    assert stream_game.started_at == datetime(2026, 12, 1, 20)
    assert stream_game.ended_at is None
    assert stream_game.duration_minutes == 11
    assert stream_game.avg_viewers == 6


@pytest.mark.asyncio
async def test_enqueue_stats_job_creates_requeues_and_preserves_done(monkeypatch):
    monkeypatch.setattr(repository.settings, "STREAM_STATS_AGGREGATION_DELAY_SECONDS", 660)
    session_row = SimpleNamespace(
        id=5,
        stream_id=10,
        status="finalized",
        ended_at=datetime(2026, 12, 1, 21),
    )
    session = FakeSession([FakeResult(scalar=None)])
    job = await repository.enqueue_stats_job(session, session_row)
    assert job.status == "pending"
    assert job.stream_session_id == 5
    assert job.stream_id == 10
    assert job.check_at == datetime(2026, 12, 1, 21) + timedelta(seconds=660)
    assert session.added == [job]

    existing = SimpleNamespace(
        status="failed",
        check_at=None,
        last_error="temporary",
        locked_at=datetime(2026, 12, 1),
        locked_by="worker",
    )
    update_session = FakeSession([FakeResult(scalar=existing)])
    updated = await repository.enqueue_stats_job(update_session, session_row)
    assert updated is existing
    assert existing.status == "pending"
    assert existing.last_error is None
    assert existing.locked_at is None and existing.locked_by is None

    done = SimpleNamespace(status="done")
    done_session = FakeSession([FakeResult(scalar=done)])
    assert await repository.enqueue_stats_job(done_session, session_row) is done
    assert done_session.flushed == 0


@pytest.mark.asyncio
async def test_mark_session_finalized_enqueues_only_finalized_status(monkeypatch):
    session = SimpleNamespace(
        id=1,
        stream_id=2,
        status="collecting",
        ended_at=None,
        finalized_at=None,
        finalize_reason=None,
        updated_at=None,
    )
    db = FakeSession()
    enqueue = AsyncMock(return_value="job")
    monkeypatch.setattr(repository, "enqueue_stats_job", enqueue)

    job = await repository.mark_session_finalized(
        db, session, ended_at=datetime(2026, 12, 1), reason="offline"
    )

    assert job == "job"
    assert session.status == "finalized"
    assert session.ended_at == datetime(2026, 12, 1)
    enqueue.assert_awaited_once_with(db, session)

    enqueue.reset_mock()
    await repository.mark_session_finalized(
        db, session, ended_at=datetime(2026, 12, 1), reason="short", status="skipped"
    )
    enqueue.assert_not_awaited()


@pytest.mark.asyncio
async def test_write_stream_titles_skips_duplicates_and_invalid_entries():
    started = datetime(2026, 12, 1)
    db = FakeSession([FakeResult(rows=[("Existing", started)])])
    snapshot = {
        "title_history": [
            {"title": "Existing", "changed_at": started.isoformat()},
            {"title": "Bad date", "changed_at": "bad"},
            {"title": "New", "changed_at": (started + timedelta(minutes=5)).isoformat()},
            {"title": "", "changed_at": started.isoformat()},
        ]
    }

    await repository._write_stream_titles(db, stream_id=9, snapshot=snapshot)

    assert len(db.added) == 1
    assert db.added[0].title == "New"
    assert db.added[0].is_initial is False


@pytest.mark.asyncio
async def test_finalize_session_short_stream_is_skipped_before_stream_writes(monkeypatch):
    stream_session = SimpleNamespace(
        id=1,
        stream_id=2,
        started_at=datetime(2026, 12, 1, 10),
        last_sample_at=None,
        ended_at=None,
    )
    db = FakeSession()
    snapshot = {"metrics": {}}
    monkeypatch.setattr(repository, "build_session_snapshot", AsyncMock(return_value=snapshot))
    monkeypatch.setattr(runtime_metrics, "recalculate_all_metrics", Mock())
    monkeypatch.setattr(repository, "mark_session_finalized", AsyncMock(return_value=None))
    monkeypatch.setattr(repository.settings, "STREAM_MIN_AGGREGATE_SECONDS", 600)

    result = await repository.finalize_session(
        db,
        stream_session,
        ended_at=datetime(2026, 12, 1, 10, 5),
        reason="short",
    )

    assert result is snapshot
    repository.mark_session_finalized.assert_awaited_once()
    assert repository.mark_session_finalized.await_args.kwargs["status"] == "skipped"
    assert db.statements == []


@pytest.mark.asyncio
async def test_finalize_session_persists_stream_and_queues_aggregation(monkeypatch):
    started = datetime(2026, 12, 1, 10)
    ended = started + timedelta(minutes=20)
    stream = SimpleNamespace(
        id=2,
        ended_at=None,
        duration_minutes=None,
        avg_viewers=None,
        max_viewers=None,
        followers_gained=None,
        title=None,
        updated_at=None,
    )
    session_row = SimpleNamespace(
        id=1,
        stream_id=2,
        started_at=started,
        last_sample_at=None,
        ended_at=None,
    )
    snapshot = {
        "title_start": "First title",
        "metrics": {
            "avg_viewers": 20.6,
            "max_viewers": 50,
            "followers_delta": 3,
        },
        "games_summary": [{"category_name": "Game"}],
    }
    db = FakeSession([FakeResult(scalar=stream)])
    monkeypatch.setattr(repository, "build_session_snapshot", AsyncMock(return_value=snapshot))
    monkeypatch.setattr(runtime_metrics, "recalculate_all_metrics", Mock())
    write_titles = AsyncMock()
    write_games = AsyncMock(return_value=[9])
    sync_tags = AsyncMock()
    monkeypatch.setattr("pipeline.load.load_stream_games.sync_stream_tags", sync_tags)
    mark_finalized = AsyncMock(return_value=SimpleNamespace(id=3))
    monkeypatch.setattr(repository, "_write_stream_titles", write_titles)
    monkeypatch.setattr(repository, "_write_stream_games", write_games)
    monkeypatch.setattr(repository, "mark_session_finalized", mark_finalized)
    monkeypatch.setattr(repository.settings, "STREAM_MIN_AGGREGATE_SECONDS", 600)

    result = await repository.finalize_session(
        db, session_row, ended_at=ended, reason="offline"
    )

    assert result is snapshot
    assert stream.ended_at == ended
    assert stream.duration_minutes == 20
    assert stream.avg_viewers == 21
    assert stream.max_viewers == 50
    assert stream.followers_gained == 3
    assert stream.title == "First title"
    write_titles.assert_awaited_once_with(db, stream_id=2, snapshot=snapshot)
    write_games.assert_awaited_once_with(db, stream_id=2, games_summary=snapshot["games_summary"])
    sync_tags.assert_awaited_once_with(db, stream)
    mark_finalized.assert_awaited_once_with(
        db, session_row, ended_at=ended, reason="offline"
    )


def test_round_int_handles_values_and_bad_input():
    assert repository._round_int(1.6) == 2
    assert repository._round_int("2.2") == 2
    assert repository._round_int("broken") is None
    assert repository._round_int(None) is None
