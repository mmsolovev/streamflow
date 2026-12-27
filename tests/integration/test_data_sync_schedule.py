import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from database.models import (
    DataSyncSchedule, Game, GameMetadataHLTB, GameMetadataIGDB,
    Stream, StreamRuntimeSession, StreamStatsJob,
)
from pipeline.delivery import sheets_utils
from pipeline.orchestrator import data_sync, refresh_recent_hltb
from services import hltb_service
from utils.time_utils import utc_now_naive


async def test_single_claim_and_persisted_retry(pg_sessions, monkeypatch):
    jobs = (data_sync.DISCOVER_RELEASES, data_sync.UPDATE_DATES)
    await data_sync.register_jobs(jobs)
    claims = await asyncio.gather(*(data_sync.claim_job(jobs) for _ in range(4)))
    [claim] = [claim for claim in claims if claim is not None]
    job = claim.job
    await data_sync.finish_job(claim, "provider unavailable")
    async with pg_sessions() as db:
        row = await db.get(DataSyncSchedule, job.name)
        assert row.last_error == "provider unavailable" and row.failure_count == 1
        assert row.lease_until is None and row.last_success_at is None
        assert row.next_run_at > utc_now_naive() + timedelta(minutes=4)
    assert await data_sync.claim_job(jobs=(job,)) is None

    run = AsyncMock(return_value=None)
    monkeypatch.setattr(data_sync, "run_job", run)
    assert await data_sync.run_due(jobs, once=True) == 0
    (other,) = [candidate for candidate in jobs if candidate != job]
    run.assert_awaited_once_with(other)
    async with pg_sessions() as db:
        row = await db.get(DataSyncSchedule, other.name)
        assert row.last_success_at is not None and row.next_run_at > row.last_success_at
    assert await data_sync.claim_job(jobs) is None


async def test_expired_claim_is_recovered_without_accepting_stale_completion(pg_sessions):
    job = data_sync.DISCOVER_RELEASES
    await data_sync.register_jobs((job,))
    old_claim = await data_sync.claim_job((job,))
    async with pg_sessions() as db:
        row = await db.get(DataSyncSchedule, job.name)
        row.lease_until = utc_now_naive() - timedelta(seconds=1)
        await db.commit()
    new_claim = await data_sync.claim_job((job,))
    assert old_claim.token != new_claim.token
    await data_sync.finish_job(old_claim, None)
    async with pg_sessions() as db:
        row = await db.get(DataSyncSchedule, job.name)
        assert row.run_id == new_claim.token and row.last_success_at is None
        assert row.failure_count == 1
    await data_sync.finish_job(new_claim, None)


async def test_sheets_publish_daily_or_when_stream_aggregation_finishes(pg_sessions):
    job = data_sync.PUBLISH_SHEETS
    now = utc_now_naive()
    await data_sync.register_jobs((job,))
    daily = await data_sync.claim_job((job,))
    await data_sync.finish_job(daily, None)
    async with pg_sessions() as db:
        stream = Stream(started_at=now)
        db.add(stream)
        await db.flush()
        live = StreamRuntimeSession(
            stream_id=stream.id, twitch_stream_id="123", started_at=now,
            last_sample_at=now, status="collecting",
        )
        db.add(live)
        await db.flush()
        stats = StreamStatsJob(stream_id=stream.id, stream_session_id=live.id, check_at=now)
        db.add(stats)
        await db.commit()
        runtime_id = live.id
        stats_id = stats.id
    assert await data_sync.claim_job((job,)) is None
    async with pg_sessions() as db:
        (await db.get(StreamRuntimeSession, runtime_id)).status = "finalized"
        await db.commit()
    assert await data_sync.claim_job((job,)) is None
    async with pg_sessions() as db:
        stats = await db.get(StreamStatsJob, stats_id)
        stats.status = "done"
        stats.updated_at = now
        await db.commit()
    event = await data_sync.claim_job((job,))
    assert event.source_ready_at == now
    newer = now + timedelta(seconds=1)
    async with pg_sessions() as db:
        stats = await db.get(StreamStatsJob, stats_id)
        stats.updated_at = newer
        await db.commit()
    await data_sync.finish_job(event, None)
    next_event = await data_sync.claim_job((job,))
    assert next_event.source_ready_at == newer
    await data_sync.finish_job(next_event, None)
    assert await data_sync.claim_job((job,)) is None
    async with pg_sessions() as db:
        row = await db.get(DataSyncSchedule, job.name)
        row.next_run_at = now
        await db.commit()
    assert (await data_sync.claim_job((job,))).job == job


@pytest.mark.parametrize("job", [data_sync.UPDATE_DATES, data_sync.REFRESH_RECENT_HLTB])
async def test_provider_job_never_retries_before_its_minimum_interval(pg_sessions, job):
    await data_sync.register_jobs((job,))
    claim = await data_sync.claim_job((job,))
    await data_sync.finish_job(claim, "unavailable")
    async with pg_sessions() as db:
        row = await db.get(DataSyncSchedule, job.name)
        assert row.next_run_at >= row.started_at + job.interval
        row.next_run_at = utc_now_naive() - timedelta(minutes=1)
        await db.commit()
    assert await data_sync.claim_job((job,)) is None


async def test_only_one_sheets_publisher_can_hold_the_slot(pg_sessions, monkeypatch):
    monkeypatch.setattr(sheets_utils.settings, "DATA_SYNC_SHEETS_ENABLED", True)
    monkeypatch.setattr(sheets_utils, "async_engine", pg_sessions.kw["bind"])
    async with sheets_utils.sheets_publish_slot() as first:
        assert first
        async with sheets_utils.sheets_publish_slot() as second:
            assert not second
    async with sheets_utils.sheets_publish_slot() as next_publisher:
        assert next_publisher


async def test_hltb_refresh_only_reads_requested_game_and_preserves_values_on_failure(pg_sessions, monkeypatch):
    stale = utc_now_naive() - timedelta(days=35)
    async with pg_sessions() as db:
        games = [Game(name=name) for name in ("Legacy", "Provider", "Edited")]
        db.add_all(games)
        await db.flush()
        legacy_id, provider_id, edited_id = [game.id for game in games]
        db.add_all([
            GameMetadataHLTB(game_id=legacy_id, hltb_id="1", hltb_all_styles=10, synced_at=stale),
            GameMetadataHLTB(game_id=provider_id, hltb_id="2", hltb_all_styles=11,
                             hltb_coop=3, synced_at=stale),
            GameMetadataHLTB(game_id=edited_id, hltb_id="3", hltb_all_styles=12, synced_at=stale),
        ])
        await db.commit()

    async def fetch(hltb_id):
        if hltb_id == 3:
            return None
        return SimpleNamespace(
            game_id=hltb_id, game_name="From HLTB", main_story=20, main_extra=None,
            completionist=None, all_styles=21, coop_time=None, mp_time=None, review_score=None,
        )

    lookup = AsyncMock(side_effect=fetch)
    monkeypatch.setattr(hltb_service, "_fetch_hltb_entry_by_id", lookup)
    await asyncio.gather(
        hltb_service.refresh_stale_hltb(provider_id), hltb_service.refresh_stale_hltb(provider_id),
    )
    await hltb_service.refresh_stale_hltb(edited_id)
    await hltb_service.refresh_stale_hltb(edited_id)
    assert [call.args for call in lookup.await_args_list] == [(2,), (3,)]
    async with pg_sessions() as db:
        legacy = await db.get(GameMetadataHLTB, legacy_id)
        provider = await db.get(GameMetadataHLTB, provider_id)
        edited = await db.get(GameMetadataHLTB, edited_id)
        assert (legacy.hltb_all_styles, legacy.synced_at) == (10, stale)
        assert (provider.hltb_all_styles, provider.hltb_coop) == (21, 3)
        assert provider.synced_at > stale
        assert (edited.hltb_all_styles, edited.synced_at) == (12, stale)


async def test_daily_hltb_refresh_checks_only_first_week_and_can_add_first_result(pg_sessions, monkeypatch):
    now = datetime(2026, 12, 27, 12)
    monkeypatch.setattr(hltb_service, "utc_now_naive", lambda: now)
    async with pg_sessions() as db:
        recent, old, future, already_checked = [
            Game(name=name) for name in ("New Game", "Old Game", "Future Game", "Checked")
        ]
        db.add_all([recent, old, future, already_checked])
        await db.flush()
        recent_id, old_id = recent.id, old.id
        for game, age in ((recent, 5), (old, 7), (future, -1), (already_checked, 2)):
            db.add(GameMetadataIGDB(
                game_id=game.id, igdb_id=str(game.id), release_date=now - timedelta(days=age),
            ))
        already_checked.hltb_last_refresh_attempt_at = now - timedelta(hours=3)
        await db.commit()

    lookup = AsyncMock(return_value=SimpleNamespace(
        game_id=500, game_name="New Game", main_story=20, main_extra=None,
        completionist=None, all_styles=21, coop_time=None, mp_time=None, review_score=None,
    ))
    monkeypatch.setattr(hltb_service.hltb_workers, "lookup", lookup)
    assert await hltb_service.recent_hltb_candidates(6) == [recent_id]
    assert await hltb_service.refresh_stale_hltb(old_id, recent_release=True) is None
    assert await hltb_service.refresh_stale_hltb(recent_id, recent_release=True) is True
    assert await hltb_service.recent_hltb_candidates(6) == []
    assert await hltb_service.refresh_stale_hltb(recent_id, recent_release=True) is None
    lookup.assert_awaited_once()
    async with pg_sessions() as db:
        metadata = await db.get(GameMetadataHLTB, recent_id)
        assert (metadata.hltb_id, metadata.hltb_all_styles, metadata.synced_at) == ("500", 21, now)
    now += timedelta(days=1)
    assert recent_id in await hltb_service.recent_hltb_candidates(6)
    assert await hltb_service.refresh_stale_hltb(recent_id, recent_release=True) is True
    assert lookup.await_count == 2
    now += timedelta(days=1)
    assert recent_id not in await hltb_service.recent_hltb_candidates(6)


async def test_recent_hltb_job_stops_on_provider_error(monkeypatch):
    candidates = AsyncMock(return_value=[1, 2, 3])
    refresh = AsyncMock(side_effect=[True, False])
    monkeypatch.setattr(refresh_recent_hltb, "recent_hltb_candidates", candidates)
    monkeypatch.setattr(refresh_recent_hltb, "refresh_stale_hltb", refresh)
    monkeypatch.setattr(refresh_recent_hltb, "REQUEST_PAUSE_SECONDS", 0)
    assert await refresh_recent_hltb.run() == 1
    candidates.assert_awaited_once_with(6)
    assert [call.args for call in refresh.await_args_list] == [(1,), (2,)]
