"""Shared runtime reads for archive jobs."""
from sqlalchemy import select

from database.db import AsyncSessionLocal
from database.models import StreamRuntimeSession


async def current_live_stream_id() -> int | None:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(StreamRuntimeSession.stream_id)
            .where(StreamRuntimeSession.status == "collecting")
            .order_by(StreamRuntimeSession.started_at.desc())
            .limit(1)
        )
        value = result.scalar_one_or_none()
        return int(value) if value is not None else None


async def stream_is_live() -> bool:
    return await current_live_stream_id() is not None
