from contextlib import nullcontext
from dataclasses import replace
from datetime import datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from database.models import (
    Game, GameAlias, GameMediaAsset, GameMetadataIGDB, GameMetadataTwitchTracker,
    GameStats, Stream, StreamGame, Tag, UserProfile, game_tags, streamers_on_stream,
)
from pipeline.ingest.twitchtracker_parser import (
    StreamPageData, TitleChange, StreamGameEntry, TwitchTrackerGameRow, TwitchTrackerStreamRow, load_streams_json,
)
from pipeline.load import load_stream_page as pages
from pipeline.load import load_game_meta as meta, load_game_stats as stats, load_games as games
from pipeline.load import load_participants as participants
from pipeline.load import load_recommendations as rec, load_streams as streams
from services import recommendations_service
from utils.time_utils import tracker_to_utc


async def test_recommendation_lifecycle(pg_session):
    db = pg_session
    game = await rec.create_game(db, "Hades")
    assert await rec.find_game_by_query(db, " HADES ") is game
    normalized = rec.normalize_recommendation_name("Hades")
    assert await rec.find_game_by_normalized_name(db, normalized) is game
    assert await rec.find_existing_game(db, query="unknown", metadata_title="Hades") is game
    assert await rec.find_existing_game(db, query="Hades") is game
    assert await rec.find_existing_game(db, query="unknown") is None
    assert await rec.add_recommendation(db, game, "Alice", note="first")
    assert not await rec.add_recommendation(db, game, "alice", note="changed")
    assert await rec.add_recommendation(db, game, "bob")
    await db.commit()
    first = await rec.find_user_recommendation(db, game.id, "alice")
    assert first["recommendation_note"] == "first"
    await rec.remove_recommendation(db, first["user_id"], game.id)
    assert await rec.load_user_recommendations(db, "alice") == []
    assert [r["game_id"] for r in await rec.load_user_recommendations(db, "bob")] == [game.id]
    assert await rec.existing_recommendation_titles(db) == {"Hades"}


@pytest.mark.parametrize("note", [None, "personal"])
async def test_interest_preserves_manual_note(pg_session, note):
    game = await rec.create_game(pg_session, "Portal")
    await rec.add_recommendation(pg_session, game, "viewer", note=note)
    args = dict(user_login="viewer", note="auto")
    for enabled in (True, False):
        changed = await rec.set_release_interest_recommendation(
            pg_session, game.id, interested=enabled, **args,
        )
        assert changed == (note is None)
    row = await rec.find_user_recommendation(pg_session, game.id, "viewer")
    if note:
        assert row["recommendation_note"] == note
    else:
        assert row is None


async def test_expiry_only_removes_stale_twitch_votes(pg_session, monkeypatch):
    db = pg_session
    monkeypatch.setattr(recommendations_service, "AsyncSessionLocal", lambda: nullcontext(db))
    old = await rec.create_game_with_igdb(db, name="Old", release_date=datetime(2010, 1, 1))
    future = await rec.create_game_with_igdb(db, name="Future", release_date=datetime(2099, 1, 1))
    for game in (old, future):
        await rec.add_upcoming_release_note(db, game.id)
    await rec.add_recommendation(db, old, "viewer")
    assert await recommendations_service.refresh_recommendation_lifecycle() == 1
    assert await recommendations_service.refresh_recommendation_lifecycle() == 0
    assert await rec.find_user_recommendation(db, old.id, "viewer")
    assert await rec.find_user_recommendation(db, future.id, rec.UPCOMING_RELEASE_LOGIN)
    assert not await rec.find_user_recommendation(db, old.id, rec.UPCOMING_RELEASE_LOGIN)
    assert await rec.existing_recommendation_titles(db) == {"Old", "Future"}


async def test_release_flags(pg_session):
    db = pg_session
    game = await rec.create_game_with_igdb(db, name="Next", release_date=datetime(2099, 1, 1),
                                           igdb_score=89.44, description_en="Description",
                                           raw_payload='{"genres":[]}', cover_url="https://example.org/cover.jpg")
    for _ in range(2):
        await rec.add_upcoming_release_note(db, game.id)
    assert len(await rec.load_user_recommendations(db, rec.UPCOMING_RELEASE_LOGIN)) == 1
    assert await rec.get_upcoming_games(db) == [game]
    assert game.igdb_metadata.igdb_score == 89.4
    args = dict(user_login="host", note="auto")
    assert await rec.set_release_interest_recommendation(db, game.id, interested=True, **args)
    assert not await rec.set_release_interest_recommendation(db, game.id, interested=True, **args)
    assert not await rec.set_release_interest_recommendation(db, game.id, interested=False,
                                                           user_login="absent", note="auto")
    for flag, changed in [(True, True), (True, False), (False, True)]:
        assert await rec.set_streamer_interested(db, game.id, "host", flag) == changed
    assert await rec.iter_games_missing_descriptions(db, limit=1) == [game]
    for setter in (rec.set_game_short_description, rec.set_game_translated_description):
        assert not await setter(db, game, " ")
        assert await setter(db, game, " Text ")
        assert not await setter(db, game, "Text")
    assert await rec.iter_games_missing_descriptions(db) == []
    game.igdb_metadata.release_date = datetime(2020, 1, 1)
    assert await rec.update_release_dates(db, [game]) == 1
    assert await rec.get_upcoming_games(db) == []
    assert await rec.update_release_dates(db, []) == 0


async def test_metadata_enrichment(pg_session):
    db = pg_session
    game = await rec.create_game(db, "Inside")
    assert not await meta.apply_igdb_patch(db, game_id=game.id, patch={})
    assert not await meta.apply_hltb_patch(db, game_id=game.id, patch={})
    for expected in [True, False]:
        assert await meta.apply_hltb_patch(db, game_id=game.id, patch={"hltb_main_story": 3.5}) == expected
    candidates = await meta.select_igdb_enrichment_candidates(db, only_game_id=game.id, limit=1)
    assert candidates[0].has_hltb and not candidates[0].has_igdb
    patch = dict(raw_payload='{"id":77}', description_en="Story", release_date=datetime(2020, 1, 1),
                 steam_url="https://example.org/game")
    for expected in [True, False]:
        assert await meta.apply_igdb_patch(db, game_id=game.id, igdb_id="77", patch=patch) == expected
    assert await meta.select_igdb_enrichment_candidates(db) == []
    assert (await db.get(GameMetadataIGDB, game.id)).raw_payload == {"id": 77}
    for url in ["https://example.org/image.jpg", None]:
        await meta.apply_igdb_patch(db, game_id=game.id, patch={"cover_url": url})
        assert bool(await db.scalar(select(GameMediaAsset.id))) == bool(url)
    tag = Tag(name="Unique genre", tag_type="genre")
    db.add(tag)
    payload = {"genres": [None, {}, {"name": tag.name}], "platforms": [{"name": "unknown"}]}
    for _ in range(2):
        await meta.link_igdb_genres_and_platforms(db, game_id=game.id, payload=payload)
    assert (await db.scalars(select(game_tags.c.tag_id))).all() == [tag.id]


async def test_game_alias_priority_and_slug(pg_session):
    db = pg_session
    game = await games.get_or_create_game(db, {}, "My Game")
    assert await games.make_unique_slug(db, "My Game") == "my-game-2"
    assert await games.get_or_create_game(db, {}, "MY GAME", source="twitch") is game
    await games.adopt_game_name(db, game, "my game", source="igdb")
    await games.adopt_game_name(db, game, "Another", source="twitch")
    assert game.name == "MY GAME"
    assert await db.scalar(select(GameAlias.alias)) == game.name
    assert await rec.find_game_with_igdb(db, "my game") is game


async def test_tracker_stream_import_is_repeatable(pg_session):
    db = pg_session
    row = TwitchTrackerStreamRow(date=datetime(2026, 1, 1, 20), duration_hours=1.5, avg_viewers=10,
                                 max_viewers=20, followers=3, views=120, title="IRL",
                                 games=["Inside", "Inside", "Just Chatting"])
    assert (await streams.sync_streams(db, [row], {})).added == 1
    assert (await streams.sync_streams(db, [row], {})).unchanged == 1
    await db.commit()
    db.expunge_all()
    assert (await streams.sync_streams(db, [row], {})).unchanged == 1
    stream = (await db.scalars(select(Stream))).one()
    assert stream.started_at == tracker_to_utc(row.date)
    assert stream.duration_minutes == 90
    changed = replace(row, title="Changed @guest", games=["Just Chatting", "New"])
    assert (await streams.sync_streams(db, [changed], {}, sync_participants_from_title=True)).updated == 1
    names = select(Game.name).join(StreamGame).order_by(StreamGame.position)
    assert (await db.scalars(names)).all() == changed.games
    reversed_row = replace(changed, games=list(reversed(changed.games)))
    assert (await streams.sync_streams(db, [reversed_row], {})).updated == 1
    assert (await db.scalars(names)).all() == reversed_row.games
    await db.commit()
    db.expunge_all()
    assert (await streams.sync_streams(db, [], {})).deleted == 0
    assert (await streams.sync_streams(db, [], {}, prune_missing=True)).deleted == 1
    assert await db.scalar(select(Stream.id)) is None


async def test_title_participants_use_twitch_names_and_refresh_legacy_profiles(pg_session, monkeypatch):
    db = pg_session
    twitch_names = {"hellkoty": "HellKoty", "vetal_911": "VETAL_911"}
    lookup = AsyncMock(side_effect=twitch_names.get)
    monkeypatch.setattr(participants, "get_user_display_name", lookup)

    stream = Stream(title="Co-op", started_at=datetime(2026, 12, 18))
    db.add(stream)
    legacy = await participants.get_or_create_user_by_login(db, "hellkoty")
    await db.execute(
        streamers_on_stream.insert().values(stream_id=stream.id, streamer_id=legacy.id, role="guest")
    )

    titles = ["With @hellkoty", "Later with @Vetal_911 and @HELLKOTY", "With @unknown_guest"]
    assert await participants.sync_stream_participants_from_titles(db, stream, titles)
    rows = (
        await db.execute(
            select(UserProfile.login, UserProfile.display_name, UserProfile.user_id)
            .join(streamers_on_stream, streamers_on_stream.c.streamer_id == UserProfile.user_id)
            .where(streamers_on_stream.c.stream_id == stream.id)
        )
    ).all()
    assert {login: name for login, name, _ in rows} == {
        **twitch_names,
        "unknown_guest": "unknown_guest",
    }
    assert len(rows) == 3
    assert next(user_id for login, _, user_id in rows if login == "hellkoty") == legacy.id
    assert not await participants.sync_stream_participants_from_titles(db, stream, titles)

    twitch_names["unknown_guest"] = "Unknown_Guest"
    assert await participants.sync_stream_participants_from_titles(db, stream, titles)
    assert await db.scalar(
        select(UserProfile.display_name).where(UserProfile.login == "unknown_guest")
    ) == "Unknown_Guest"


async def test_tracker_stats_separate_source_from_aggregates(pg_session):
    db = pg_session
    row = TwitchTrackerGameRow(name="Inside", rank=1, hours_streamed=2.5, avg_viewers=10,
                               max_viewers=20, followers_per_hour=4.0, last_stream=datetime(2026, 1, 1))
    cache = {}
    assert (await stats.sync_game_stats(db, [row], cache)).added == 1
    await db.commit()
    assert (await stats.sync_game_stats(db, [row], cache)).unchanged == 1
    game_id = cache[row.name].id
    aggregate = await db.get(GameStats, game_id)
    aggregate.duration_minutes = 100
    assert (await stats.sync_game_stats(db, [replace(row, hours_streamed=3)], cache)).updated == 1
    assert (await db.get(GameMetadataTwitchTracker, game_id)).hours_streamed == 3
    assert aggregate.duration_minutes == 100
    assert (await stats.sync_game_stats(db, [], {}, prune_missing=True)).deleted == 1
    assert await db.get(Game, game_id) is not None


async def test_stream_page_repeat_import(pg_session, monkeypatch):
    db = pg_session
    monkeypatch.setattr(pages, "_log", lambda _: None)
    date = datetime(2026, 2, 1, 21)
    start = tracker_to_utc(date)
    page = StreamPageData(date, start, None, 30, 20, 40, 1, [TitleChange("21:00", None, "Game")],
                          [StreamGameEntry("Portal", "42", 20, 40, 30, 1)])
    for first in (True, False):
        stream, created = await pages.upsert_stream_from_page(db, page, "1234")
        assert created == first
        assert await pages.upsert_stream_titles(db, stream, page) == int(first)
        changed = await pages.upsert_stream_games_from_page(db, stream, page, {})
        assert (changed > 0) == first
        await db.commit()
        db.expunge_all()
    assert (await db.scalars(select(StreamGame))).one().duration_minutes == 30
    stream = await db.scalar(select(Stream))
    page.games.insert(0, StreamGameEntry("Inside", "77", 30, 50, 10, 2))
    await pages.upsert_stream_games_from_page(db, stream, page, {})
    await db.commit()
    page.games.reverse()
    await pages.upsert_stream_games_from_page(db, stream, page, {})
    assert (await db.scalars(select(StreamGame.duration_minutes).order_by(StreamGame.position))).all() == [30, 10]


async def test_summary_preserves_repeated_game_segments(pg_session):
    db = pg_session
    row = TwitchTrackerStreamRow(datetime(2026, 5, 1), 1.5, 10, 20, 1, 200, "Session", ["A", "B"])
    await streams.sync_streams(db, [row], {})
    first = await db.scalar(select(StreamGame).where(StreamGame.position == 0))
    db.add(StreamGame(stream_id=first.stream_id, game_id=first.game_id, position=2, duration_minutes=15))
    await db.commit()
    db.expunge_all()
    assert (await streams.sync_streams(db, [row], {})).unchanged == 1
    assert (await db.scalars(select(StreamGame.duration_minutes).order_by(StreamGame.position))).all() == [
        None, None, 15,
    ]


async def test_tracker_same_day_midnight_and_incomplete_reimport(pg_session, monkeypatch, tmp_path):
    db = pg_session
    monkeypatch.setattr(streams, "tracker_to_utc", lambda dt: dt - timedelta(hours=3))
    late = TwitchTrackerStreamRow(date=datetime(2026, 1, 1, 23, 30), duration_hours=2,
                                  avg_viewers=15, max_viewers=22, followers=3, views=80,
                                  title="Late", games=["Inside"])
    early = replace(late, date=datetime(2026, 1, 1, 20, 30), title="Early", games=["Portal"])
    after = replace(late, date=datetime(2026, 1, 2, 2, 30), title="After")
    assert (await streams.sync_streams(db, [after, late, early], {})).added == 3
    await db.commit()
    db.expunge_all()
    assert (await streams.sync_streams(db, [early, late, after], {})).unchanged == 3
    rows = (await db.scalars(select(Stream).order_by(Stream.started_at))).all()
    assert [(s.title, s.started_at) for s in rows] == [
        (r.title, r.date - timedelta(hours=3)) for r in [early, late, after]
    ]
    middle = rows[1]
    middle.title = "Manual"
    segment = await db.scalar(select(StreamGame).where(StreamGame.stream_id == middle.id))
    segment.duration_minutes = 91
    await db.commit()
    db.expunge_all()
    path = tmp_path / "partial.json"
    path.write_text('[{"date":"01/Jan/2026 23:30","title":" ","followers":0,"views":null}]', encoding="utf8")
    assert (await streams.sync_streams(db, load_streams_json(path), {})).updated == 1
    await db.commit()
    db.expunge_all()
    saved = (await db.execute(select(Stream, StreamGame).join(StreamGame)
                              .where(Stream.external_id == late.date.isoformat()))).one()
    assert (saved.Stream.title, saved.Stream.duration_minutes, saved.Stream.views_gained,
            saved.Stream.followers_gained, saved.StreamGame.duration_minutes) == ("Manual", 120, 80, 0, 91)
