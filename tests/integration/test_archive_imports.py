"""Exercise ETL entry points against disposable databases and fake Helix responses."""
from datetime import datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from config import settings
from services import clip_sync as clips
from database.models import Clip, Movie, MovieRecording, MovieTag, Stream, StreamRecording
from pipeline.orchestrator import import_movies, refresh_clip_metrics, sync_clips
from services import vod_archive as sync_vods

NOW = datetime(2026, 1, 2, 12)


@pytest.fixture
def helix(monkeypatch):
    monkeypatch.setattr(settings, "CLIENT_ID", "test-client")
    monkeypatch.setattr(settings, "TWITCH_ACCESS_TOKEN", "test-token")
    monkeypatch.setattr(settings, "TWITCH_PRIMARY_CHANNEL", "testchannel")
    monkeypatch.setattr(clips.helix, "_broadcaster_id_cache", {})
    monkeypatch.setattr(clips, "ensure_valid_token", AsyncMock(return_value="valid"))
    for module in (clips, clips.store, clips.helix):
        monkeypatch.setattr(module, "utc_now_naive", lambda: NOW + timedelta(days=1))
    archive = []

    async def get(http, url, headers, params, *, client_id):
        assert client_id == "test-client"
        if url.endswith("/users"):
            return {"data": [{"id": "100"}]}
        if url.endswith("/games"):
            return {"data": [{"id": "42", "name": "Inside"}]}
        assert url.endswith("/clips")
        if isinstance(params, list):
            return {"data": [item for item in archive if ("id", item["id"]) in params]}
        return {"data": list(archive)}

    monkeypatch.setattr(clips.helix, "api_get", get)
    return archive


def item(cid, **fields):
    return dict(id=cid, url="https://example.invalid/" + cid, created_at="2026-01-02T12:15:00Z",
                creator_name="Viewer", creator_id="555", duration=11.5, title="Test", **fields)


async def test_clip_window_refresh_restore_and_purge(pg_sessions, helix, monkeypatch):
    async with pg_sessions() as db:
        stream = Stream(started_at=NOW, external_id="123")
        db.add(stream)
        await db.flush()
        db.add(StreamRecording(stream_id=stream.id, source="twitch", url="https://example.invalid/1",
                               twitch_video_id="11"))
        await db.commit()
        helix.extend([item("a", game_id="42", video_id="11"), item("b")])
        assert await clips.sync_clips_window(NOW, NOW + timedelta(hours=1)) == 2
        assert await clips.sync_clips_window(NOW, NOW + timedelta(hours=1)) == 0
        first, other = (await db.scalars(select(Clip).order_by(Clip.external_id))).all()
        assert first.stream_id == stream.id and first.game_id and first.creator_user_id
        assert first.creator_user_id == other.creator_user_id
        assert first.duration_seconds == 11 and other.game_id is None
        helix[1]["game_id"] = "42"
        assert await clips._backfill_game_ids(None, {}, client_id="test-client") == 1
        await db.refresh(other)
        assert other.game_id == first.game_id

        monkeypatch.setattr(clips, "CLIPS_PAGE_SIZE", 1)
        removed = helix.pop()
        helix[0]["view_count"] = 99
        for i in range(1, 4):
            assert await clips.refresh_clip_metrics(["b", "a", "b"], return_missing=True) == (1, {"b"})
            await db.refresh(other)
            assert other.missing_checks == i
            assert (other.deleted_at is not None) == (i == 3)
        await db.refresh(first)
        assert first.views_count == 99 and first.game_id == other.game_id
        assert await clips.purge_deleted_clips() == 0
        helix.append(removed)
        await clips.refresh_clip_metrics(["b"])
        await db.refresh(other)
        assert other.missing_checks == 0 and other.deleted_at is None
        helix.pop()
        await refresh_clip_metrics.run(passes=3)
        assert list(await db.scalars(select(Clip.external_id))) == ["a"]


async def test_full_clip_sync_deduplicates_overlapping_windows(pg_sessions, helix):
    async with pg_sessions() as db:
        await clips.sync_clips()
        db.add_all([Stream(started_at=NOW), Stream(started_at=NOW + timedelta(hours=3))])
        await db.commit()
        helix.append(item("same", game_id="42", view_count=1))
        await clips.sync_clips()
        existing = await db.scalar(select(Clip))
        existing.deleted_at = NOW
        existing.missing_checks = 3
        await db.commit()
        db.expire_all()
        helix[0]["view_count"] = 17
        await clips.sync_clips()
        await clips.sync_clips()
        row, = (await db.scalars(select(Clip))).all()
        assert row.deleted_at == NOW and row.missing_checks == 3
        assert row.views_count == 17 and row.external_id == "same"
        assert await sync_clips._cursor() is None
        assert not await sync_clips._stream_is_live()


async def test_vods_exact_legacy_missing_and_outage(pg_sessions, monkeypatch):
    fetch = AsyncMock(return_value=None)
    monkeypatch.setattr(sync_vods, "_fetch_vods", fetch)
    async with pg_sessions() as db:
        exact = Stream(started_at=NOW, external_id="123", duration_minutes=90)
        legacy = Stream(started_at=NOW - timedelta(days=3), ended_at=NOW - timedelta(hours=71))
        db.add_all([exact, legacy])
        await db.commit()
        def vod(key, broadcast, when, duration):
            return dict(id=key, stream_id=broadcast, url=f"https://www.twitch.tv/videos/{key}",
                        created_at=when.isoformat() + "Z", duration=duration)

        fetch.return_value = [vod("1", "123", NOW, "10m"), vod("2", "123", NOW, "2h"),
                              vod("3", "", legacy.started_at, "30m")]
        assert await sync_vods.run()
        assert await sync_vods.run()
        rows = (await db.execute(select(StreamRecording.stream_id, StreamRecording.twitch_video_id))).all()
        assert sorted(rows) == sorted([(exact.id, "2"), (legacy.id, "3")])
        fetch.return_value = None
        assert not await sync_vods.run()
        assert all(await db.scalars(select(StreamRecording.is_available)))
        fetch.return_value = []
        assert await sync_vods.run()
        assert not any(await db.scalars(select(StreamRecording.is_available)))


async def test_movies_reimport_adds_only_new_recordings(pg_sessions, tmp_path):
    source = tmp_path / "movies.txt"
    metadata = tmp_path / "series.json"
    metadata.write_text('{"series":{"seasons":[{"season_number":1,"episodes":'
                        '[{"episode_number":1,"title_ru":"Pilot","imdb_rating":8.5}]}]}}', encoding="utf-8")
    text = ("header\n01.01.2025 invalid\n01.01.2025 Сериал (сериал 2004) Lost Сезон 1 серии 1-2\n"
            "02.01.2025 Фильм (2000) Film 8.0 8.12 https://example.invalid/1")
    source.write_text(text, encoding="utf-8")
    assert await import_movies.import_file(source, metadata) == (3, 3)
    source.write_text(text + " https://example.invalid/2", encoding="utf-8")
    assert await import_movies.import_file(source, metadata) == (0, 3)
    async with pg_sessions() as db:
        rows = (await db.scalars(select(Movie).order_by(Movie.id))).all()
        assert [m.title for m in rows] == ["Pilot", "Сериал — S01E02", "Фильм"]
        assert rows[0].imdb_rating == 8.5
        assert sorted(await db.scalars(select(MovieTag.name))) == ["Сериал", "Сериал", "Фильм"]
        assert len(list(await db.scalars(select(MovieRecording)))) == 2


async def test_chat_import_preview_aliases_and_replay(pg_sessions, tmp_path, monkeypatch):
    from database.models import ChatMessage, StreamChatParticipant
    from pipeline.orchestrator import import_chat_logs as chat

    monkeypatch.setattr(settings, "OWNER_TWITCH_USER_ID", "100")
    monkeypatch.setattr(settings, "TWITCH_PRIMARY_CHANNEL", "demo")
    args = chat.build_parser().parse_args([
        "--path", str(tmp_path), "--timezone", "UTC", "--batch-size", "2",
        "--no-lookup-twitch", "--channel-alias", "old=demo", "--dry-run",
    ])
    with pytest.raises(FileNotFoundError):
        await chat.run(args)
    (tmp_path / "chat.txt").write_text(
        "broken\n[2026-01-02 11:00:00] #demo viewer: before\n"
        "[2026-01-02 12:00:00] #old viewer: hello\n"
        "[2026-01-02 12:00:01] #demo viewer: !help\n"
        "[2026-01-02 12:00:02] #other viewer: ignored\n", encoding="utf-8",
    )
    async with pg_sessions() as db:
        db.add(Stream(started_at=NOW, ended_at=NOW + timedelta(hours=2)))
        await db.commit()
        preview = await chat.run(args)
        assert (preview.malformed, preview.skipped_channel, preview.would_insert) == (1, 1, 3)
        assert await db.scalar(select(ChatMessage.id)) is None
        args.dry_run = False
        result = await chat.run(args)
        assert (result.inserted, result.batches, result.linked_to_stream) == (3, 2, 2)
        again = await chat.run(args)
        assert (again.inserted, again.updated) == (0, 3)
        rows = list(await db.scalars(select(ChatMessage).order_by(ChatMessage.created_at)))
        assert len(rows) == 3 and rows[0].stream_id is None and rows[2].is_command
        assert {m.channel_login for m in rows} == {"demo"}
        assert list(await db.scalars(select(StreamChatParticipant.messages_count))) == [2]


@pytest.mark.parametrize("changed", [True, False])
async def test_rollback_does_not_overwrite_later_edit(pg_sessions, changed):
    from pipeline.orchestrator import rollback_stats
    from services import stats_history as history

    parser = rollback_stats.build_parser()
    async with pg_sessions() as db:
        stream = Stream(started_at=NOW, title="manual" if changed else "imported", duration_minutes=120)
        db.add(stream)
        await db.flush()
        batch = await history.begin_batch(db, source=history.SOURCE_RUNTIME, stream_id=stream.id)
        for field, old, new in (("title", "original", "imported"), ("duration_minutes", 90, 120)):
            history.record_change(db, batch, entity=history.ENTITY_STREAM, entity_id=stream.id,
                                  field=field, old_value=old, new_value=new)
        await history.finalize_batch(db, batch)
        await db.commit()
        assert await rollback_stats.run(parser.parse_args(["--batch", "999999"])) == 2
        assert await rollback_stats.run(parser.parse_args(["--stream", "999999"])) == 0
        selector = ["--batch", str(batch.id)] if changed else ["--stream", str(stream.id)]
        assert await rollback_stats.run(parser.parse_args(selector)) == int(changed)
        await db.refresh(stream)
        await db.refresh(batch)
        assert stream.duration_minutes == 90
        assert stream.title == ("manual" if changed else "original")
        assert batch.status == (history.STATUS_PARTIALLY_REVERTED if changed else history.STATUS_REVERTED)
