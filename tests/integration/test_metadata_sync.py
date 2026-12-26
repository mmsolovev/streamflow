"""Run maintenance imports without any external requests."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from sqlalchemy import select

from database import sync_game_metadata as igdb, sync_genres_platforms as taxonomy
from database import sync_hltb_metadata as hltb, sync_holidays
from database.models import CalendarDay, Game, GameMetadataHLTB, GameMetadataIGDB, Holiday, Tag, game_tags


async def test_holidays_skip_invalid_and_do_not_duplicate(pg_sessions, tmp_path, monkeypatch):
    path = tmp_path / "holidays.json"
    path.write_text('{"invalid": [], "xx-12": [], "32-01": [], "29-02": [{"name":" Demo ",'
                    ' "desc":" Test "}, {"name":" "}]}', encoding="utf-8")
    monkeypatch.setattr(sync_holidays, "HOLIDAYS_JSON", path)
    await sync_holidays.sync_holidays()
    await sync_holidays.sync_holidays()
    async with pg_sessions() as db:
        assert (await db.execute(select(CalendarDay.day, CalendarDay.month))).all() == [(29, 2)]
        assert (await db.execute(select(Holiday.name, Holiday.description))).all() == [("Demo", "Test")]


async def test_hltb_timeout_subtitle_skip_and_force(pg_sessions, monkeypatch):
    client = Mock()
    monkeypatch.setattr(hltb, "HowLongToBeat", lambda: client)
    monkeypatch.setattr(hltb, "HLTB_RETRY_DELAY", 0)
    monkeypatch.setattr(hltb, "HLTB_DELAY_SECONDS", 0)
    entry = SimpleNamespace(game_id=9, game_name="Example", similarity=0.95,
                            main_story=12.5, main_extra=0, completionist=14, all_styles=0.0,
                            coop_time=None, mp_time=0, review_score=82)
    calls = []

    def search(query, **options):
        calls.append(query)
        if len(calls) == 1:
            raise TimeoutError
        return [entry, entry] if query == "Example" else []

    client.search.side_effect = search
    await hltb.sync_hltb_metadata()
    async with pg_sessions() as db:
        game = Game(name="Example: Edition®")
        db.add_all([game, Game(name="Just Chatting"), Game(name="Unknown")])
        await db.commit()
        await hltb.sync_hltb_metadata()
        row, = (await db.scalars(select(GameMetadataHLTB))).all()
        assert row.game_id == game.id and row.hltb_id == "9"
        assert row.hltb_main_extra is None and row.hltb_all_styles is None
        assert row.hltb_main_story == 12.5 and "Just Chatting" not in calls
        calls.clear()
        entry.main_story = 13
        await hltb.sync_hltb_metadata()
        assert "Example" not in calls
        await hltb.sync_hltb_metadata(force=True)
        await db.refresh(row)
        assert row.hltb_main_story == 13


async def test_taxonomy_and_game_metadata_replay(pg_sessions, monkeypatch):
    genres = [{"name": "Adventure", "slug": "adventure"}, {"name": ""}]
    platforms = [{"name": "PC (Microsoft Windows)", "slug": "pc"}, {"name": "Other", "slug": "pc"}]
    monkeypatch.setattr(taxonomy, "fetch_genres", AsyncMock(return_value=genres))
    monkeypatch.setattr(taxonomy, "fetch_platforms", AsyncMock(return_value=platforms))
    await taxonomy.sync_genres_platforms()
    await taxonomy.sync_genres_platforms()
    payload = dict(id=77, name="Example", summary="Original", total_rating=85.23,
                   genres=[*genres, {"name": "Missing"}], platforms=[platforms[0], {}, {"name": "Missing"}])
    lookup = AsyncMock(side_effect=lambda state, http, name: None if name == "Unknown" else payload)
    monkeypatch.setattr(igdb, "_igdb_search", lookup)
    await igdb.sync_game_metadata()
    async with pg_sessions() as db:
        assert list(await db.scalars(select(Tag.name).where(Tag.slug == "pc"))) == ["PC (Microsoft Windows)"]
        game = Game(name="Example")
        db.add_all([game, Game(name="Unknown")])
        await db.commit()
        await igdb.sync_game_metadata()
        db.add(Game(name="Conflicting"))
        await db.commit()
        payload["summary"] = "Updated"
        await igdb.sync_game_metadata()
        row, = (await db.scalars(select(GameMetadataIGDB))).all()
        assert row.game_id == game.id and row.description_en == "Updated"
        assert round(float(row.igdb_score), 1) == 85.2
        links = await db.scalars(select(Tag.name).join(game_tags, game_tags.c.tag_id == Tag.id)
                                 .where(game_tags.c.game_id == game.id))
        assert sorted(links) == ["Adventure", "PC (Microsoft Windows)"]
