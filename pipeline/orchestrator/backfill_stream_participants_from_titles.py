"""Backfill stream participants and the Coop tag from all stored title rows.

The script is idempotent. It uses the union of ``streams.title`` and every
``stream_titles.title`` row, so a participant mentioned only after the first
title change is not lost.

Preview the changes first::

    python -m pipeline.orchestrator.backfill_stream_participants_from_titles

Apply them::

    python -m pipeline.orchestrator.backfill_stream_participants_from_titles --apply
"""

from __future__ import annotations

import argparse
import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from database.db import AsyncSessionLocal
from database.models import Stream
from pipeline.load.load_participants import sync_stream_participants_from_titles
from pipeline.load.load_stream_games import sync_stream_tags

log = logging.getLogger("streams.backfill_participants")


async def run(*, apply: bool, progress_every: int = 100) -> tuple[int, int]:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Stream)
            .options(selectinload(Stream.titles))
            .order_by(Stream.id)
        )
        streams = result.scalars().unique().all()

        changed_streams = 0

        for index, stream in enumerate(streams, start=1):
            titles = [stream.title]
            titles.extend(title.title for title in stream.titles)

            changed = await sync_stream_participants_from_titles(
                session,
                stream,
                titles,
            )
            await sync_stream_tags(session, stream)

            if changed:
                changed_streams += 1
            if progress_every and (
                index == 1
                or index % progress_every == 0
                or index == len(streams)
            ):
                log.info(
                    "Participant backfill progress: %d/%d streams, changed=%d",
                    index,
                    len(streams),
                    changed_streams,
                )

        if apply:
            await session.commit()
        else:
            await session.rollback()

        return len(streams), changed_streams


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="commit participant and stream-tag changes; without it only preview",
    )
    parser.add_argument("--progress-every", type=int, default=100)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.progress_every < 1:
        raise SystemExit("--progress-every must be positive")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    streams, changed = asyncio.run(
        run(apply=args.apply, progress_every=args.progress_every)
    )
    log.info(
        "Stream participant backfill %s: streams=%d changed=%d",
        "applied" if args.apply else "preview",
        streams,
        changed,
    )


if __name__ == "__main__":
    main()
