"""Guard CLI network preparation separately from short catalog write transactions."""
import asyncio
import time
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert

from database.db import AsyncSessionLocal
from database.models import CatalogImportLease as Lease
from pipeline.load.load_game_meta import try_catalog_import
from pipeline.ingest.igdb_api import igdb_pool

TTL = timedelta(minutes=10)


def _now():
    return func.timezone("UTC", func.clock_timestamp())


class ImportExpired(Exception):
    """The caller must discard prefetched data."""


class Reservation:
    def __init__(self):
        self.token = uuid4()
        self.renew_at = time.monotonic() + 60

    async def acquire(self):
        async with AsyncSessionLocal() as db:
            if not await try_catalog_import(db):
                return False
            statement = insert(Lease).values(id=1, token=self.token, expires_at=_now() + TTL)
            token = await db.scalar(statement.on_conflict_do_update(
                index_elements=[Lease.id],
                set_={"token": self.token, "expires_at": _now() + TTL},
                where=Lease.expires_at <= _now(),
            ).returning(Lease.token))
            await db.commit()
            return token == self.token

    async def renew_if_due(self):
        if time.monotonic() < self.renew_at:
            return
        async with AsyncSessionLocal() as db:
            token = await db.scalar(update(Lease).where(
                Lease.token == self.token, Lease.expires_at > _now(),
            ).values(expires_at=_now() + TTL).returning(Lease.token))
            if token is None:
                raise ImportExpired
            await db.commit()
        self.renew_at = time.monotonic() + 60

    async def begin_write(self, session):
        # A stats worker may be finishing a job. Never wait with a connection.
        for attempt in range(4):
            if await try_catalog_import(session):
                token = await session.scalar(select(Lease.token).where(
                    Lease.token == self.token, Lease.expires_at > _now(),
                ).with_for_update())
                if token is None:
                    raise ImportExpired
                return True
            await session.rollback()
            if attempt < 3:
                await asyncio.sleep(1)
        return False

    async def release(self):
        async with AsyncSessionLocal() as db:
            await db.execute(delete(Lease).where(Lease.token == self.token))
            await db.commit()


async def run_import(work):
    reservation = Reservation()
    if not await reservation.acquire():
        print("Catalog import or aggregation already running. Retry after it finishes.")
        return 1
    try:
        async with igdb_pool(requests_per_second=1):
            return await work(reservation)
    except ImportExpired:
        print("Catalog import reservation expired. Discarding results.")
        return 1
    finally:
        await reservation.release()
