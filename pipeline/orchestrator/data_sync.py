"""Run due data refreshes, one at a time, outside the bot and HTTP processes."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import signal
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert

from config import settings
from database.db import AsyncSessionLocal, async_engine
from database.models import (
    Clip, DataSyncSchedule, Game, GameMetadataHLTB, GameMetadataIGDB,
    StreamRecording, StreamRuntimeSession, StreamStatsJob,
)


log = logging.getLogger(__name__)
POLL_SECONDS = 60
CLAIM_LOCK = (4701, 1)
LEASE_GRACE = timedelta(minutes=2)


@dataclass(frozen=True)
class Job:
    name: str
    module: str
    interval: timedelta
    timeout: int
    args: tuple[str, ...] = ()
    offline_only: bool = False
    strict_interval: bool = False


@dataclass(frozen=True)
class Claim:
    job: Job
    token: UUID
    source_ready_at: datetime | None = None


DISCOVER_RELEASES = Job(
    "release-discovery", "import_igdb_releases", timedelta(days=1), 180, ("--scheduled",)
)
UPDATE_DATES = Job(
    "release-dates", "update_upcoming_release_dates", timedelta(days=1), 180, ("--scheduled",),
    strict_interval=True,
)
PUBLISH_SHEETS = Job(
    "sheets", "sync_sheets", timedelta(days=1), 480, offline_only=True
)
REFRESH_RECENT_HLTB = Job(
    "recent-hltb", "refresh_recent_hltb", timedelta(hours=1), 180, strict_interval=True
)


SYNC_STEAM_WISHLIST = Job(
    "steam-wishlist", "sync_wishlist", timedelta(hours=6), 900, ("--steam",),
    strict_interval=True,
)
REFRESH_STEAM_METADATA = Job(
    "steam-metadata", "refresh_steam_metadata", timedelta(hours=1), 300,
    strict_interval=True,
)


REFRESH_STEAM_RELEASE_DATES = Job(
    "steam-release-dates", "refresh_steam_metadata", UPDATE_DATES.interval, UPDATE_DATES.timeout,
    ("--release-dates",), strict_interval=True,
)


def available_jobs() -> tuple[Job, ...]:
    jobs = [REFRESH_RECENT_HLTB]
    if settings.STEAM_ACCOUNT_ID:
        jobs.extend((REFRESH_STEAM_METADATA, REFRESH_STEAM_RELEASE_DATES))
        if settings.IGDB_CLIENT_ID and settings.IGDB_CLIENT_SECRET:
            jobs.append(SYNC_STEAM_WISHLIST)
    if settings.IGDB_CLIENT_ID and settings.IGDB_CLIENT_SECRET:
        jobs.extend((DISCOVER_RELEASES, UPDATE_DATES))
    if settings.DATA_SYNC_SHEETS_ENABLED:
        if not Path("config/credentials.json").is_file():
            log.warning("Sheets refresh disabled: service-account file is missing")
        else:
            jobs.append(PUBLISH_SHEETS)
    return tuple(jobs)


def _now():
    return func.timezone("UTC", func.clock_timestamp())


async def register_jobs(jobs: tuple[Job, ...]) -> None:
    if jobs:
        async with AsyncSessionLocal() as session:
            await session.execute(
                insert(DataSyncSchedule)
                .values([{"name": job.name, "next_run_at": _now()} for job in jobs])
                .on_conflict_do_nothing(index_elements=[DataSyncSchedule.name])
            )
            await session.commit()


async def claim_job(jobs: tuple[Job, ...]) -> Claim | None:
    if not jobs:
        return None
    by_name = {job.name: job for job in jobs}
    async with AsyncSessionLocal() as session:
        if not await session.scalar(select(func.pg_try_advisory_xact_lock(*CLAIM_LOCK))):
            return None
        if await session.scalar(
            select(DataSyncSchedule.name).where(DataSyncSchedule.lease_until > _now()).limit(1)
        ):
            return None

        offline_jobs = [job.name for job in jobs if job.offline_only]
        if offline_jobs:
            freshness = timedelta(seconds=max(180, settings.STREAM_RUNTIME_SAMPLE_SECONDS * 3))
            is_live = await session.scalar(select(StreamRuntimeSession.id).where(
                StreamRuntimeSession.status == "collecting",
                func.coalesce(
                    StreamRuntimeSession.last_sample_at, StreamRuntimeSession.updated_at,
                    StreamRuntimeSession.created_at, StreamRuntimeSession.started_at,
                ) > _now() - freshness,
            ).limit(1))
            if is_live is not None:
                for name in offline_jobs:
                    by_name.pop(name)

        due = DataSyncSchedule.next_run_at <= _now()
        source_ready_at = None
        if PUBLISH_SHEETS.name in by_name:
            pending = await session.scalar(select(StreamStatsJob.id).where(
                StreamStatsJob.status.in_(("pending", "processing")),
                StreamStatsJob.check_at >= _now() - timedelta(days=1),
            ).limit(1))
            if pending is not None:
                by_name.pop(PUBLISH_SHEETS.name)
            else:
                source_ready_at = await session.scalar(select(func.max(StreamStatsJob.updated_at)).where(
                    StreamStatsJob.status == "done",
                ))
                if source_ready_at is not None:
                    due = or_(due, and_(
                        DataSyncSchedule.name == PUBLISH_SHEETS.name,
                        DataSyncSchedule.failure_count == 0,
                        or_(
                            DataSyncSchedule.published_through.is_(None),
                            DataSyncSchedule.published_through < source_ready_at,
                        ),
                    ))

        frequency_limits = [
            or_(
                DataSyncSchedule.name != job.name,
                DataSyncSchedule.started_at.is_(None),
                DataSyncSchedule.started_at <= _now() - job.interval,
            )
            for job in by_name.values() if job.strict_interval
        ]
        row = await session.scalar(
            select(DataSyncSchedule)
            .where(DataSyncSchedule.name.in_(by_name), due, *frequency_limits)
            .order_by(DataSyncSchedule.next_run_at, DataSyncSchedule.name)
            .limit(1)
            .with_for_update()
        )
        if row is None:
            return None
        job = by_name[row.name]
        token = uuid4()
        if row.run_id is not None:
            row.failure_count += 1
            row.last_error = "Previous worker stopped before completing the job"
        row.run_id = token
        row.started_at = _now()
        row.next_run_at = func.least(DataSyncSchedule.next_run_at, _now())
        row.lease_until = _now() + timedelta(seconds=job.timeout) + LEASE_GRACE
        await session.commit()
        return Claim(job, token, source_ready_at if job.name == PUBLISH_SHEETS.name else None)


async def finish_job(claim: Claim, error: str | None) -> None:
    job, token = claim.job, claim.token
    async with AsyncSessionLocal() as session:
        stmt = update(DataSyncSchedule).where(
            DataSyncSchedule.name == job.name, DataSyncSchedule.run_id == token
        )
        values = dict(finished_at=_now(), lease_until=None, run_id=None, last_error=error)
        if error is None:
            values.update(next_run_at=_now() + job.interval, last_success_at=_now(), failure_count=0)
            if claim.source_ready_at is not None:
                values["published_through"] = claim.source_ready_at
        else:
            count = await session.scalar(
                select(DataSyncSchedule.failure_count)
                .where(DataSyncSchedule.name == job.name, DataSyncSchedule.run_id == token)
                .with_for_update()
            )
            if count is None:
                return
            retry = job.interval if job.strict_interval else min(
                timedelta(hours=2), timedelta(minutes=5 * 2 ** min(count, 5)),
            )
            values.update(next_run_at=_now() + retry, failure_count=count + 1)
        await session.execute(stmt.values(**values))
        await session.commit()


async def run_job(job: Job) -> str | None:
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", f"pipeline.orchestrator.{job.module}", *job.args,
    )
    try:
        async with asyncio.timeout(job.timeout):
            code = await process.wait()
    except TimeoutError:
        return "Process exceeded its time budget"
    finally:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()
    return f"Process exited with code {code}" if code else None


async def run_due(jobs: tuple[Job, ...], *, once: bool = False) -> int:
    while True:
        try:
            await register_jobs(jobs)
            while True:
                claim = await claim_job(jobs)
                if claim is None:
                    if once:
                        return 0
                    await asyncio.sleep(POLL_SECONDS)
                    continue
                job = claim.job
                log.info("Starting %s", job.name)
                try:
                    error = await run_job(job)
                except asyncio.CancelledError:
                    await finish_job(claim, "Worker stopped")
                    raise
                except Exception:
                    log.exception("Could not run %s", job.name)
                    error = "Could not run the job process"
                await finish_job(claim, error)
                if error:
                    log.warning("%s: %s", job.name, error)
                else:
                    log.info("Completed %s", job.name)
                if once:
                    return 1 if error else 0
        except Exception:
            log.exception("Data refresh scheduling failed")
            if once:
                return 1
            await asyncio.sleep(POLL_SECONDS)


async def audit_sources() -> dict:
    async with AsyncSessionLocal() as session:
        await session.execute(text("SET TRANSACTION READ ONLY"))
        catalog = (await session.execute(
            select(
                func.count(Game.id).label("games"),
                func.count(GameMetadataIGDB.game_id).label("igdb_rows"),
                func.count(GameMetadataHLTB.game_id).label("hltb_rows"),
                func.count(GameMetadataIGDB.game_id).filter(
                    GameMetadataIGDB.release_date >= _now()
                ).label("upcoming_releases"),
                func.count(GameMetadataHLTB.hltb_id).filter(
                    GameMetadataHLTB.synced_at < _now() - timedelta(days=90)
                ).label("hltb_older_than_90_days"),
                func.count(GameMetadataHLTB.game_id).filter(
                    GameMetadataHLTB.synced_at.is_(None)
                ).label("hltb_without_sync_timestamp"),
            )
            .select_from(Game)
            .outerjoin(GameMetadataIGDB)
            .outerjoin(GameMetadataHLTB)
        )).mappings().one()
        stats_jobs = await session.execute(
            select(StreamStatsJob.status, func.count()).group_by(StreamStatsJob.status)
        )
        return {
            "catalog": dict(catalog),
            "stream_stats_jobs": dict(stats_jobs.all()),
            "latest_runtime_sample": await session.scalar(select(func.max(StreamRuntimeSession.last_sample_at))),
            "latest_vod_update": await session.scalar(select(func.max(StreamRecording.updated_at))),
            "latest_clip_check": await session.scalar(select(func.max(Clip.last_checked_at))),
        }


async def main_async(args) -> int:
    try:
        if args.audit:
            print(json.dumps(await audit_sources(), default=str, indent=2))
            return 0
        jobs = available_jobs()
        if args.status:
            async with AsyncSessionLocal() as session:
                rows = (await session.execute(
                    select(DataSyncSchedule.__table__).order_by(DataSyncSchedule.name)
                )).mappings().all()
            print(json.dumps({
                "enabled": [job.name for job in jobs],
                "schedules": [dict(row) for row in rows],
            }, default=str, indent=2))
            return 0

        loop = asyncio.get_running_loop()
        task = asyncio.current_task()
        if sys.platform != "win32" and task is not None:
            loop.add_signal_handler(signal.SIGTERM, task.cancel)
        try:
            return await run_due(jobs, once=args.once)
        except asyncio.CancelledError:
            return 0
        finally:
            if sys.platform != "win32":
                loop.remove_signal_handler(signal.SIGTERM)
    finally:
        await async_engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--audit", action="store_true", help="read source coverage and freshness from PostgreSQL")
    mode.add_argument("--status", action="store_true", help="read stored schedules")
    mode.add_argument("--once", action="store_true", help="run at most one due job then exit")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    raise SystemExit(asyncio.run(main_async(parser.parse_args())))


if __name__ == "__main__":
    main()
