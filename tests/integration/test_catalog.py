from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from backend.repositories import media, recommendations
from backend.repositories.list_query import ListQuery
from database.models import (
    Clip, Game, GameMetadataIGDB, MediaAsset, Stream, StreamGame, StreamRecording,
    StreamRecordingMedia, TelegramAnnouncement, TelegramAnnouncementMedia,
    User, UserProfile, game_recommendations,
)


@pytest.fixture
async def catalog(pg_session):
    now = datetime.now(UTC).replace(tzinfo=None)
    stream = Stream(external_id="100", started_at=now)
    games = [Game(name=name) for name in ("Alpha", "Beta", "Future", "Played", "Twitch only")]
    logins = ["alice", "bob", "early", "guest", recommendations.UPCOMING_RELEASE_LOGIN]
    users = [User(profiles=[UserProfile(login=login, display_name=login)]) for login in logins]
    pg_session.add_all([stream, *games, *users])
    await pg_session.flush()
    for game in games:
        released = now + timedelta(days=30 if game.name == "Future" else -30)
        pg_session.add(GameMetadataIGDB(
            game_id=game.id, igdb_id=str(game.id), release_date=released, synced_at=now,
        ))
    pg_session.add(StreamGame(game_id=games[3].id, stream_id=stream.id, position=1))
    await pg_session.execute(game_recommendations.insert(), [
        {"user_id": users[u].id, "game_id": games[g].id, "recommendation_note": "try it"}
        for u, g in [(0, 0), (1, 0), (1, 1), (2, 2), (3, 3), (4, 4), (4, 0)]
    ])
    await pg_session.commit()
    return games, users


async def test_votes_and_pagination(pg_session, catalog):
    for offset, title, votes in [(0, "Alpha", 2), (1, "Beta", 1)]:
        items, total, all_count, stats = await recommendations.list_recommendations(
            pg_session, limit=1, offset=offset, query=ListQuery(sort="votes", direction="desc"),
        )
        assert (total, all_count, stats["votes"]) == (2, 2, 3)
        assert [(item["title"], item["votes_count"]) for item in items] == [(title, votes)]
        assert len(items[0]["recommenders_list"]) == votes


async def test_search_preserves_header_totals(pg_session, catalog):
    games, _ = catalog
    items, total, all_count, stats = await recommendations.list_recommendations(
        pg_session, limit=10, offset=0, query=ListQuery(search="bEtA"),
    )
    # Header totals include all visible games, even while searching.
    assert (total, all_count, stats["votes"]) == (1, 2, 3)
    assert items[0]["id"] == games[1].id
    assert items[0]["recommenders_list"][0]["recommendation_note"] == "try it"


async def test_duplicate_vote(pg_session, catalog):
    games, users = catalog
    with pytest.raises(IntegrityError) as exc:
        await pg_session.execute(game_recommendations.insert().values(user_id=users[1].id, game_id=games[1].id))
    assert exc.value.orig.sqlstate == "23505"


async def test_only_visible_recommenders_in_filters(pg_session, catalog):
    options = await recommendations.list_recommendations_filter_options(pg_session)
    assert {entry["login"] for entry in options["recommenders"]} == {"alice", "bob"}


async def test_clip_tags_and_hidden_clips(pg_session):
    now = datetime.now(UTC).replace(tzinfo=None)
    stream = Stream(external_id="101", started_at=now)
    pg_session.add(stream)
    await pg_session.flush()
    clips = [Clip(stream_id=stream.id, external_id=name, title=name, url=f"https://example.org/{name}",
                  created_at=now, deleted_at=now if name == "gone" else None)
             for name in ("first", "second", "gone")]
    pg_session.add_all(clips)
    await pg_session.flush()
    first, second, gone = clips
    creator = User(profiles=[UserProfile(login="author")])
    pg_session.add(creator)
    await pg_session.flush()
    first.creator_user_id = creator.id
    result = await media.update_clip_tags(pg_session, first.id, ["  Boss  fight ", "boss FIGHT", "", "Win"])
    assert result["tags"] == ["Boss fight", "Win"]
    await media.update_clip_tags(pg_session, second.id, ["Other"])
    await media.update_clip_tags(pg_session, gone.id, ["Win", "Hidden"])
    await pg_session.commit()
    filters = await media.list_filter_options(pg_session, section="clips")
    assert [entry["key"] for entry in filters["creators"]] == [f"creator:{creator.id}"]
    assert [entry["key"] for entry in filters["streams"]] == [f"stream:{stream.id}"]
    options = await media.list_clip_tag_options(pg_session)
    assert {option["key"] for option in options} == {"tag:boss fight", "tag:win", "tag:other"}
    items, total, all_count = await media.list_clips(pg_session, limit=10, offset=0, filters=["tag:win"])
    assert (total, all_count) == (1, 2)
    assert [item["id"] for item in items] == [first.id]
    await media.update_clip_tags(pg_session, first.id, [])
    assert (await media.get_clip_tags(pg_session, first.id))["tags"] == []
    assert (await media.get_clip_tags(pg_session, second.id))["tags"] == ["Other"]


async def test_recording_preview_priority_and_nearest_announcement(pg_session):
    now = datetime(2026, 1, 1, 12)
    stream = Stream(title="Launch", started_at=now)
    game = Game(name="Inside")
    pg_session.add_all([stream, game])
    await pg_session.flush()
    pg_session.add(StreamGame(stream_id=stream.id, game_id=game.id, position=1))
    recording = StreamRecording(stream_id=stream.id, source="twitch", url="https://twitch.tv/videos/1")
    hidden = StreamRecording(stream_id=stream.id, source="twitch", url="https://twitch.tv/videos/2",
                             is_available=False)
    pg_session.add_all([recording, hidden])
    await pg_session.flush()

    async def add_image(name, minutes=None, status="observed"):
        asset = MediaAsset(storage_kind="url", url=f"https://example.org/{name}.jpg",
                           created_at=now, updated_at=now)
        pg_session.add(asset)
        await pg_session.flush()
        if minutes is None:
            pg_session.add(StreamRecordingMedia(recording_id=recording.id, asset_id=asset.id,
                                                role=name, created_at=now))
        else:
            post = TelegramAnnouncement(chat_id=-1, message_id=asset.id,
                                        posted_at=now + timedelta(minutes=minutes), status=status)
            pg_session.add(post)
            await pg_session.flush()
            pg_session.add(TelegramAnnouncementMedia(announcement_id=post.id, asset_id=asset.id,
                                                     created_at=now))
        await pg_session.commit()
        return asset.url

    async def preview():
        items, total, all_count = await media.list_recordings(
            pg_session, limit=10, offset=0, search="launch", filters=[f"game:{game.id}", "source:twitch"],
        )
        assert (total, all_count) == (1, 1)
        assert items[0]["id"] == recording.id
        assert items[0]["games"] == ["Inside"]
        return items[0]["thumbnail_url"]

    twitch = await add_image("twitch_preview")
    await add_image("outside", -61)
    await add_image("ignored", 0, "skipped")
    assert await preview() == twitch
    await add_image("far", 45)
    telegram = await add_image("nearest", -5)
    assert await preview() == telegram
    manual = await add_image("manual_preview")
    assert await preview() == manual
