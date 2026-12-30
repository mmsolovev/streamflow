"""Mirror the public profile feed. No database connection is held during HTTP."""
import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert

from database.db import AsyncSessionLocal
from database.models import SevenTvEvent, SevenTvSwitch, SevenTvSync, User
from services.seventv_catalog import Catalog
from services.streamer_service import resolve_primary_streamer_id

logger = logging.getLogger(__name__)


def _now():
    return datetime.now(UTC).replace(tzinfo=None)


async def sync_history(channel: str, provider: Catalog, *, pause: float = 1):
    now = _now()
    lease = now + timedelta(minutes=5)
    # One worker per channel. A crashed worker cannot block future runs.
    async with AsyncSessionLocal.begin() as db:
        state = await db.scalar(
            insert(SevenTvSync).values(channel=channel, next_attempt=lease)
            .on_conflict_do_update(
                index_elements=["channel"], set_={"next_attempt": lease},
                where=SevenTvSync.next_attempt <= now,
            ).returning(SevenTvSync)
        )
        if not state:
            return
        previous, scanned = state.head_ids, state.scanned_at

    complete = False
    head = []
    try:
        # 7TV limits relatedEvents to 10 pages of 100 raw events.
        for page in range(1, 11):
            if page > 1:
                await asyncio.sleep(pause)
            result = await provider.history(channel, page)
            items = result["items"]
            switches = result.get("switches", [])
            if page == 1:
                head = [item["id"] for item in items + switches]
                if head and head == previous and scanned and now - scanned < timedelta(days=1):
                    break
                scanned = now
            if items or switches:
                async with AsyncSessionLocal.begin() as db:
                    for model, rows in ((SevenTvEvent, items), (SevenTvSwitch, switches)):
                        if rows:
                            await db.execute(
                                insert(model).values([dict(item, channel=channel) for item in rows])
                                .on_conflict_do_nothing(index_elements=["channel", "id"])
                            )
            if not result["has_more"]:
                break
        complete = True
    finally:
        finished = _now()
        values = dict(failed=not complete, next_attempt=finished + timedelta(minutes=15 if complete else 5))
        if complete:
            values.update(synced_at=finished, scanned_at=scanned, head_ids=head)
        async with AsyncSessionLocal.begin() as db:
            await db.execute(update(SevenTvSync).where(
                SevenTvSync.channel == channel, SevenTvSync.next_attempt == lease,
            ).values(**values))


async def history_loop():
    while True:
        try:
            async with AsyncSessionLocal() as db:
                streamer = await db.get(User, await resolve_primary_streamer_id(db))
                channel = streamer.twitch_user_id if streamer else None
            if channel:
                await sync_history(channel, Catalog())
        except Exception as exc:
            logger.warning("7TV history sync failed (%s)", type(exc).__name__)
        await asyncio.sleep(60)
