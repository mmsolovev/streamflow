"""Check a bounded batch of games in their first week after release."""

import argparse
import asyncio
import logging

from services.hltb_service import recent_hltb_candidates, refresh_stale_hltb


log = logging.getLogger(__name__)
BATCH_SIZE = 6
REQUEST_PAUSE_SECONDS = 2


async def run() -> int:
    candidates = await recent_hltb_candidates(BATCH_SIZE)
    for index, game_id in enumerate(candidates):
        if index:
            await asyncio.sleep(REQUEST_PAUSE_SECONDS)
        if await refresh_stale_hltb(game_id, recent_release=True) is False:
            log.warning("Stopped HLTB batch after a failed check")
            return 1
    log.info("Recent HLTB releases: %d candidates", len(candidates))
    return 0


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(asyncio.run(run()))
