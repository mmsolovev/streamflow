"""Full Twitch archive import. For bounded backfill use sync_clips."""
import asyncio
import logging

from services.clip_sync import sync_clips


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    asyncio.run(sync_clips())


if __name__ == "__main__":
    main()
