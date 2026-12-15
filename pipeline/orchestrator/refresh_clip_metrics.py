"""Refresh view counts and deletion status for the complete clip archive.

Usage:
    python -m pipeline.orchestrator.refresh_clip_metrics
    python -m pipeline.orchestrator.refresh_clip_metrics --passes 3
"""

from __future__ import annotations

import argparse
import asyncio
import logging

from sqlalchemy import select

from database.db import AsyncSessionLocal
from database.models import Clip, StreamRuntimeSession

log = logging.getLogger("clips.full_metrics_refresh")


async def _clip_ids() -> list[str]:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Clip.external_id)
            .where(Clip.external_id.is_not(None))
            .order_by(Clip.created_at, Clip.id)
        )
        return [str(value) for (value,) in result.all() if value]


async def _stream_is_live() -> bool:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(StreamRuntimeSession.id)
            .where(StreamRuntimeSession.status == "collecting")
            .limit(1)
        )
        return result.scalar_one_or_none() is not None


async def run(*, passes: int) -> None:
    from database.sync_clips import purge_deleted_clips, refresh_clip_metrics

    if await _stream_is_live():
        log.warning("Full metrics refresh skipped: an active stream was detected")
        return

    ids = await _clip_ids()
    if not ids:
        log.info("No clips found")
        return

    log.info("Starting full clip metrics refresh: clips=%d, passes=%d", len(ids), passes)
    pending_ids = ids
    for current_pass in range(1, passes + 1):
        if await _stream_is_live():
            log.warning("Full metrics refresh stopped: a stream started")
            return
        updated = 0
        missing_ids: set[str] = set()
        checked_total = len(pending_ids)
        for offset in range(0, len(pending_ids), 100):
            batch = pending_ids[offset : offset + 100]
            batch_updated, batch_missing = await refresh_clip_metrics(
                batch,
                return_missing=True,
            )
            updated += batch_updated
            missing_ids.update(batch_missing)
            log.info(
                "Metrics refresh pass %d: checked=%d/%d, returned=%d",
                current_pass,
                min(offset + len(batch), checked_total),
                checked_total,
                updated,
            )
        log.info(
            "Metrics refresh pass %d completed: checked=%d, returned=%d, still_missing=%d",
            current_pass,
            checked_total,
            updated,
            len(missing_ids),
        )
        pending_ids = sorted(missing_ids)
        if not pending_ids:
            break

    purged = await purge_deleted_clips(older_than_days=0)
    log.info("Full clip metrics refresh completed: physically_deleted=%d", purged)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--passes",
        type=int,
        default=3,
        help="Successful exact-ID passes used to confirm removed clips (default: 3)",
    )
    args = parser.parse_args()
    if args.passes < 1:
        raise SystemExit("--passes must be positive")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    asyncio.run(run(passes=args.passes))


if __name__ == "__main__":
    main()
