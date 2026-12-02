from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from telegram import vod_jobs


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

    def scalar_one_or_none(self):
        return self.scalar


class FakeSession:
    def __init__(self, results=()):
        self.results = iter(results)
        self.statements = []

    async def execute(self, statement):
        self.statements.append(statement)
        return next(self.results)


@pytest.mark.asyncio
async def test_create_job_inserts_waiting_task_and_converts_datetimes():
    session = FakeSession([FakeResult(rows=[]), FakeResult(scalar=31)])
    started = datetime(2026, 12, 1, 15, tzinfo=timezone.utc)
    ended = datetime(2026, 12, 1, 16, tzinfo=timezone.utc)

    result = await vod_jobs.create_job(
        session,
        announcement_id=8,
        stream_id="broadcast-1",
        stream_db_id=12,
        stream_started_at=started,
        stream_ended_at=ended,
        check_delay_seconds=600,
    )

    assert result == 31
    sql = str(session.statements[1].compile())
    params = session.statements[1].compile().params
    assert "ON CONFLICT" in sql.upper()
    assert params["announcement_id"] == 8
    assert params["stream_id"] == "broadcast-1"
    assert params["stream_started_at"] == datetime(2026, 12, 1, 15)
    assert params["status"] == "waiting"
    assert params["attempts"] == 0


@pytest.mark.asyncio
async def test_create_job_backfills_existing_pending_selection_but_keeps_admin_choice():
    existing = SimpleNamespace(
        stream_id="same",
        stream_db_id=None,
        announcement_id=None,
        status="pending_selection",
        check_at=None,
        updated_at=None,
    )
    session = FakeSession([FakeResult(rows=[existing])])

    result = await vod_jobs.create_job(
        session,
        announcement_id=5,
        stream_id="same",
        stream_db_id=17,
        stream_started_at=None,
        stream_ended_at=None,
        check_delay_seconds=120,
    )

    assert result is None
    assert existing.announcement_id == 5
    assert existing.stream_db_id == 17
    assert existing.status == "waiting"
    assert existing.check_at is not None
    assert existing.updated_at is not None

    fixed_choice = SimpleNamespace(
        stream_id="same",
        stream_db_id=17,
        announcement_id=99,
        status="waiting",
        check_at=datetime(2026, 12, 1),
        updated_at=None,
    )
    second_session = FakeSession([FakeResult(rows=[fixed_choice])])
    await vod_jobs.create_job(
        second_session,
        announcement_id=6,
        stream_id="same",
        stream_db_id=18,
        stream_started_at=None,
        stream_ended_at=None,
        check_delay_seconds=10,
    )
    assert fixed_choice.announcement_id == 99
    assert fixed_choice.stream_db_id == 17


@pytest.mark.asyncio
async def test_defer_recent_jobs_no_start_short_circuits_and_mutates_matching_rows():
    empty_session = FakeSession()
    assert await vod_jobs.defer_recent_jobs(
        empty_session, stream_id="new", started_at=None, window_seconds=600
    ) == 0
    assert empty_session.statements == []

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    jobs = [SimpleNamespace(check_at=now, updated_at=None)]
    session = FakeSession([FakeResult(rows=jobs)])
    assert await vod_jobs.defer_recent_jobs(
        session,
        stream_id="new",
        started_at=now,
        window_seconds=600,
    ) == 1
    assert jobs[0].check_at is None
    assert jobs[0].updated_at is not None


@pytest.mark.asyncio
async def test_claim_due_returns_locked_rows_and_applies_limit():
    jobs = [SimpleNamespace(id=1), SimpleNamespace(id=2)]
    session = FakeSession([FakeResult(rows=jobs)])

    result = await vod_jobs.claim_due(
        session, now=datetime(2026, 12, 1), limit=2
    )

    assert result == jobs
    sql = str(session.statements[0].compile())
    assert session.statements[0]._for_update_arg.skip_locked is True
    assert "LIMIT" in sql.upper()
    assert session.statements[0].compile().params["param_1"] == 2


@pytest.mark.asyncio
async def test_resolved_urls_deduplicates_and_skips_missing_recordings():
    session = FakeSession(
        [
            FakeResult(
                rows=[
                    (None, SimpleNamespace(url="url-1")),
                    (None, SimpleNamespace(url="url-1")),
                    (None, None),
                    (None, SimpleNamespace(url="url-2")),
                ]
            )
        ]
    )

    assert await vod_jobs.resolved_urls(session, 7) == ["url-1", "url-2"]


@pytest.mark.asyncio
async def test_mark_resolved_only_updates_supplied_recording_fields():
    session = FakeSession([FakeResult()])

    await vod_jobs.mark_resolved(session, job_id=4, recording_id=8, stream_db_id=9)

    params = session.statements[0].compile().params
    assert params["status"] == "resolved"
    assert params["recording_id"] == 8
    assert params["stream_db_id"] == 9
    assert params["last_error"] is None


@pytest.mark.asyncio
async def test_mark_failed_retries_then_becomes_terminal():
    retry_session = FakeSession([FakeResult()])
    retried = await vod_jobs.mark_failed(
        retry_session,
        job_id=4,
        error="temporary",
        attempts=2,
        max_attempts=5,
    )
    retry_params = retry_session.statements[0].compile().params
    assert retried is False
    assert retry_params["attempts"] == 2
    assert retry_params["last_error"] == "temporary"
    assert retry_params["check_at"] > datetime.now(timezone.utc).replace(tzinfo=None)

    terminal_session = FakeSession([FakeResult()])
    terminal = await vod_jobs.mark_failed(
        terminal_session,
        job_id=4,
        error="permanent",
        attempts=5,
        max_attempts=5,
    )
    terminal_params = terminal_session.statements[0].compile().params
    assert terminal is True
    assert terminal_params["status"] == "failed"
    assert terminal_params["last_error"] == "permanent"


@pytest.mark.asyncio
async def test_recent_finished_streams_maps_pairs():
    ended = datetime(2026, 12, 1, 21)
    session = FakeSession([FakeResult(rows=[(3, ended), (4, None)])])

    assert await vod_jobs.recent_finished_streams(session, since=ended - timedelta(hours=1)) == [
        (3, ended),
        (4, None),
    ]
