"""Report differences between inherited and computed tags as JSON Lines. Read only."""
import asyncio
import json

from sqlalchemy import select, text

from database.db import AsyncSessionLocal
from database.models import Stream, Tag
from services.stream_tags import automatic_ids, decisions, visible_ids


async def discrepancies(session):
    names = dict((await session.execute(select(Tag.id, Tag.name))).all())
    # Include streams with no links: all automatic tags may have been removed in the old editor.
    streams = await session.execute(select(Stream.id, Stream.title).order_by(Stream.id))
    for stream in streams:
        auto = await automatic_ids(session, stream)
        rules = await decisions(session, stream.id)
        legacy = {key for key, decision in rules.items() if decision == "legacy"}
        excluded = {key for key, decision in rules.items() if decision == "exclude"}
        extra = legacy - auto
        missing = auto - await visible_ids(session, stream.id) - excluded
        if extra or missing:
            yield {
                "stream_id": stream.id,
                "legacy_only": [names[key] for key in sorted(extra)],
                "automatic_only": [names[key] for key in sorted(missing)],
            }


async def main():
    async with AsyncSessionLocal() as session:
        await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        async for row in discrepancies(session):
            print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
