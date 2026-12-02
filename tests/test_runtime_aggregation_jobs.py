from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from database.models import StreamRuntimeSession, StreamStatsJob
from runtime import aggregation_jobs


class FakeResult:
    def __init__(self, rows=(), rowcount=0):
        self.rows = list(rows)
        self.rowcount = rowcount

    def scalars(self):
        return self

    def all(self):
        return self.rows


class FakeSession:
    def __init__(self, *, rows=(), get_map=None, rowcount=0):
        self.rows = list(rows)
        self.get_map = get_map or {}
        self.rowcount = rowcount
        self.statements = []
        self.flush_count = 0
        self.commits = 0
        self.rollbacks = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def execute(self, statement):
        self.statements.append(statement)
        return FakeResult(self.rows, self.rowcount)

    async def get(self, model, key):
        return self.get_map.get((model, key))

    async def flush(self):
        self.flush_count += 1

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


def _job(**overrides):
    values = {
        "id": 5,
        "stream_id": 10,
        "stream_session_id": 20,
        "status": "pending",
        "attempts": 0,
        "check_at": datetime(2026, 12, 1),
        "locked_at": None,
        "locked_by": None,
        "last_error": None,
        "updated_at": None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_next_retry_at_grows_exponentially_and_caps():
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    assert timedelta(seconds=115) <= aggregation_jobs.next_retry_at(1) - now <= timedelta(seconds=125)
    assert aggregation_jobs.next_retry_at(3) > aggregation_jobs.next_retry_at(2)
    assert aggregation_jobs.next_retry_at(99) - now <= timedelta(seconds=aggregation_jobs.RETRY_MAX_SECONDS + 5)


@pytest.mark.asyncio
async def test_claim_due_marks_rows_processing_and_increments_attempts():
    jobs = [_job(attempts=None), _job(id=6, attempts=2)]
    session = FakeSession(rows=jobs)

    claimed = await aggregation_jobs.claim_due(
        session, now=datetime(2026, 12, 1, 21), limit=4
    )

    assert claimed == jobs
    assert [(job.status, job.attempts) for job in jobs] == [
        ("processing", 1),
        ("processing", 3),
    ]
    assert all(job.locked_by == aggregation_jobs.WORKER_ID for job in jobs)
    assert all(job.locked_at == datetime(2026, 12, 1, 21) for job in jobs)
    assert session.flush_count == 1
    assert session.statements[0]._for_update_arg.skip_locked is True


@pytest.mark.asyncio
async def test_mark_done_clears_error_and_lock():
    job = _job(status="processing", last_error="stale", locked_at=datetime(2026, 1, 1), locked_by="worker")
    session = FakeSession()

    await aggregation_jobs.mark_done(session, job)

    assert job.status == "done"
    assert job.last_error is None
    assert job.locked_at is None and job.locked_by is None
    assert job.updated_at is not None
    assert session.flush_count == 1


@pytest.mark.asyncio
async def test_mark_failed_requeues_or_marks_terminal_and_truncates_error():
    pending = _job(attempts=2)
    session = FakeSession()
    await aggregation_jobs.mark_failed(session, pending, "x" * 2500)

    assert pending.status == "pending"
    assert pending.check_at is not None
    assert len(pending.last_error) == 2000
    assert pending.locked_at is None and pending.locked_by is None

    terminal = _job(attempts=aggregation_jobs.MAX_ATTEMPTS)
    await aggregation_jobs.mark_failed(session, terminal, "terminal")
    assert terminal.status == "failed"
    assert terminal.last_error == "terminal"


@pytest.mark.asyncio
async def test_process_job_marks_session_aggregated_and_job_done(monkeypatch):
    runtime_session = SimpleNamespace(
        status="collecting",
        finalized_at=None,
        updated_at=None,
    )
    job = _job()
    session = FakeSession(
        get_map={(StreamRuntimeSession, 20): runtime_session}
    )
    recompute = AsyncMock(return_value=SimpleNamespace(id=77))
    monkeypatch.setattr(aggregation_jobs.stats_aggregation_service, "recompute_stream_game_stats", recompute)
    mark_done = AsyncMock()
    monkeypatch.setattr(aggregation_jobs, "mark_done", mark_done)

    await aggregation_jobs.process_job(session, job)

    assert runtime_session.status == "aggregated"
    assert runtime_session.finalized_at is not None
    assert runtime_session.updated_at is not None
    recompute.assert_awaited_once_with(
        session,
        stream_id=10,
        stream_session_id=20,
        reason="runtime_finalized",
    )
    mark_done.assert_awaited_once_with(session, job)


@pytest.mark.asyncio
async def test_process_job_handles_missing_runtime_session(monkeypatch):
    session = FakeSession()
    job = _job()
    monkeypatch.setattr(
        aggregation_jobs.stats_aggregation_service,
        "recompute_stream_game_stats",
        AsyncMock(return_value=None),
    )
    mark_done = AsyncMock()
    monkeypatch.setattr(aggregation_jobs, "mark_done", mark_done)

    await aggregation_jobs.process_job(session, job)

    mark_done.assert_awaited_once_with(session, job)


@pytest.mark.asyncio
async def test_process_due_jobs_once_processes_claimed_job(monkeypatch):
    claimed = _job()
    db_job = _job(status="processing")
    claim_session = FakeSession(rows=[claimed])
    process_session = FakeSession(get_map={(StreamStatsJob, 5): db_job})
    sessions = iter([claim_session, process_session])
    monkeypatch.setattr(aggregation_jobs, "AsyncSessionLocal", lambda: next(sessions))
    process_job = AsyncMock()
    monkeypatch.setattr(aggregation_jobs, "process_job", process_job)

    assert await aggregation_jobs.process_due_jobs_once(limit=1) == 1
    assert claim_session.commits == 1
    assert process_session.commits == 1
    process_job.assert_awaited_once_with(process_session, db_job)


@pytest.mark.asyncio
async def test_process_due_jobs_once_failure_rolls_back_and_marks_retry(monkeypatch):
    claimed = _job()
    db_job = _job(status="processing", attempts=2)
    retry_job = _job(status="processing", attempts=2)
    runtime_session = SimpleNamespace(status="aggregating", finalize_reason=None, updated_at=None)
    claim_session = FakeSession(rows=[claimed])
    process_session = FakeSession(get_map={(StreamStatsJob, 5): db_job})
    failure_session = FakeSession(
        get_map={
            (StreamStatsJob, 5): retry_job,
            (StreamRuntimeSession, 20): runtime_session,
        }
    )
    sessions = iter([claim_session, process_session, failure_session])
    monkeypatch.setattr(aggregation_jobs, "AsyncSessionLocal", lambda: next(sessions))
    monkeypatch.setattr(
        aggregation_jobs,
        "process_job",
        AsyncMock(side_effect=RuntimeError("recompute failed")),
    )
    mark_failed = AsyncMock()
    monkeypatch.setattr(aggregation_jobs, "mark_failed", mark_failed)

    assert await aggregation_jobs.process_due_jobs_once() == 0
    assert process_session.rollbacks == 1
    mark_failed.assert_awaited_once_with(
        failure_session, retry_job, "recompute failed"
    )
    assert runtime_session.status == "failed"
    assert runtime_session.finalize_reason == "recompute failed"
    assert failure_session.commits == 1


@pytest.mark.asyncio
async def test_reset_stale_processing_returns_rowcount_and_commits(monkeypatch):
    session = FakeSession(rowcount=4)
    monkeypatch.setattr(aggregation_jobs, "AsyncSessionLocal", lambda: session)

    assert await aggregation_jobs.reset_stale_processing(older_than_seconds=30) == 4
    assert "stream_stats_jobs" in str(session.statements[0])
    assert session.commits == 1


def test_worker_clamps_interval_and_stop_handles_no_task():
    worker = aggregation_jobs.StatsAggregationWorker(interval_seconds=-1)
    assert worker.interval_seconds == 1

    async def run():
        await worker.stop()
        assert worker._stopping is True
        assert worker._task is None

    import asyncio

    asyncio.run(run())
