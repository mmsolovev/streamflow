"""Resume the complete Twitch clip archive backfill.

The regular bot worker only polls a bounded recent interval. This standalone
orchestrator is the explicit way to traverse the historical archive using the
durable cursor, and stops safely if a stream starts.

Usage:
    python -m pipeline.orchestrator.sync_clips
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select

from database.db import AsyncSessionLocal
from database.models import ClipSyncState, StreamRuntimeSession
from services.clip_archive_sync_service import (
    BACKFILL_STATE_KEY,
    ClipArchiveSyncWorker,
)

log = logging.getLogger("clips.full_backfill")


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def _stream_is_live() -> bool:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(StreamRuntimeSession.id)
            .where(StreamRuntimeSession.status == "collecting")
            .limit(1)
        )
        return result.scalar_one_or_none() is not None


async def _cursor() -> datetime | None:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(ClipSyncState.cursor_at).where(
                ClipSyncState.state_key == BACKFILL_STATE_KEY
            )
        )
        return result.scalar_one_or_none()


async def run(*, max_windows: int | None = None) -> int:
    worker = ClipArchiveSyncWorker()
    processed = 0
    while max_windows is None or processed < max_windows:
        if await _stream_is_live():
            log.warning("Backfill stopped: an active stream was detected")
            break

        before = await _cursor()
        await worker._sync_historical_backfill()
        after = await _cursor()
        processed += 1

        if after == before:
            if after is None:
                log.warning("Backfill stopped: no streams or clips define a start date")
            else:
                log.info("Backfill is complete at %s", after)
            break

        log.info("Backfill progress: cursor=%s, windows_processed=%d", after, processed)
        if after is not None and after >= _now():
            log.info("Backfill completed through the current time")
            break

    return processed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--max-windows",
        type=int,
        default=None,
        help="Process at most this many one-day windows, then exit",
    )
    return parser


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = build_parser().parse_args()
    if args.max_windows is not None and args.max_windows < 1:
        raise SystemExit("--max-windows must be positive")
    asyncio.run(run(max_windows=args.max_windows))


if __name__ == "__main__":
    main()
