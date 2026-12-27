from types import SimpleNamespace
from unittest.mock import AsyncMock

from database.models import Game, GameMetadataIGDB
from pipeline.orchestrator import enrich_descriptions_with_gpt as job


async def test_background_generation_releases_pool_and_preserves_concurrent_edits(pg_sessions, monkeypatch):
    async with pg_sessions.begin() as db:
        for index in range(1, 3):
            db.add(Game(id=index, name=f"Game {index}"))
            await db.flush()
            db.add(GameMetadataIGDB(
                game_id=index, igdb_id=str(index), description_en="English summary",
                description_ru="Сохранить", raw_payload={"summary": f"Story of game {index}"},
            ))

    checked_out = []
    pool = pg_sessions.kw["bind"].sync_engine.pool

    async def generate(summary, name):
        checked_out.append(pool.checkedout())
        if name == "Game 1":
            async with pg_sessions.begin() as db:
                meta = await db.get(GameMetadataIGDB, 1)
                meta.description_short = "Ручная правка"
        return "Новый текст"

    async def pause(seconds):
        checked_out.append(pool.checkedout())

    sleep = AsyncMock(side_effect=pause)
    translation = AsyncMock()
    generate_mock = AsyncMock(side_effect=generate)
    monkeypatch.setattr(job, "asyncio", SimpleNamespace(sleep=sleep))
    monkeypatch.setattr(job, "generate_short_description", generate_mock)
    monkeypatch.setattr(job, "translate_description_to_russian", translation)
    await job._run()
    assert checked_out == [0, 0, 0]
    translation.assert_not_called()
    sleep.assert_awaited_once_with(job.GAME_DELAY)
    generate_mock.assert_awaited_with("Story of game 2", "Game 2")
    async with pg_sessions() as db:
        assert (await db.get(GameMetadataIGDB, 1)).description_short == "Ручная правка"
        second = await db.get(GameMetadataIGDB, 2)
        assert second.description_short == "Новый текст"
        assert second.description_ru == "Сохранить"
