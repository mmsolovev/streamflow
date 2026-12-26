"""Exercise the persistent queue with a fake bot and a private PostgreSQL cluster."""
import asyncio

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy import select

from database.models import ClipSyncJob, Stream, StreamRecording, StreamRuntimeSample, StreamRuntimeSession
from runtime import collector
from services import eventsub_service, clip_archive_sync_service as archive
from database.models import TelegramAnnouncement, TelegramAnnouncementVod, TelegramPostEditOperation
from telegram import announcements, edit_queue, service, vod_jobs

START = datetime(2026, 1, 5, 18)
CHANNEL = "https://twitch.tv/test_only"
CHAT = -1000000000000
VODS = [
    {"id": str(key), "url": f"https://www.twitch.tv/videos/{key}", "stream_id": "10"}
    for key in (101, 102)
]


@pytest.fixture
async def pg_session(pg_sessions):
    async with pg_sessions() as session:
        yield session


@pytest.fixture
def app(pg_session, monkeypatch):
    monkeypatch.setattr(service, "Bot", Mock(side_effect=AssertionError("No Telegram client allowed")))
    monkeypatch.setattr(service, "fetch_vods_for_stream", AsyncMock(return_value=VODS))
    monkeypatch.setattr(service, "logger", Mock())
    return fake_telegram()


def fake_telegram():
    instance = service.TelegramService(enabled=True, token="invalid", channel_id=CHAT)
    instance.matcher = service.build_channel_link_matcher(CHANNEL)
    instance.channel_login = "test_only"
    instance.bot = SimpleNamespace(edit_message_text=AsyncMock(), edit_message_caption=AsyncMock())
    instance._http = object()
    instance.max_attempts = 2
    return instance


async def schedule(session, app, kind=None):
    post_id = await announcements.record_post(
        session, chat_id=CHAT, message_id=7, media_kind=kind, media_group_id=None,
        posted_at=START - timedelta(minutes=5), is_forward=False,
        text=None if kind else CHANNEL, caption=CHANNEL if kind else None,
        entities=[{"type": "bold", "offset": 0, "length": 5}],
    )
    await session.commit()
    snapshot = {"stream_id": "10", "started_at": START, "ended_at": START + timedelta(hours=2)}
    await app.on_stream_ended(snapshot)
    await app.on_stream_ended(snapshot)
    service.logger.exception.assert_not_called()
    job = (await session.scalars(select(TelegramAnnouncementVod))).one()
    assert job.announcement_id == post_id
    await session.commit()
    return job


async def command(session, app, job, request):
    await request(session, job.id)
    await session.commit()
    await app._process_commands()
    await session.refresh(job)


@pytest.mark.parametrize("kind", [None, "photo"])
@pytest.mark.parametrize("reverse", [vod_jobs.request_undo, vod_jobs.request_restore])
async def test_publish_then_reverse(pg_session, app, kind, reverse):
    job = await schedule(pg_session, app, kind)
    await command(pg_session, app, job, vod_jobs.request_publish)
    assert job.status == "edited" and job.publish_now_requested_at is None
    edit = app.bot.edit_message_caption if kind else app.bot.edit_message_text
    edit.assert_awaited_once()
    args = edit.await_args.kwargs
    assert (args["chat_id"], args["message_id"]) == (CHAT, 7)
    links = args["caption_entities" if kind else "entities"]
    assert [entity.url for entity in links if entity.url] == [vod["url"] for vod in VODS]
    await command(pg_session, app, job, reverse)
    assert job.status == "undone" and job.undo_requested_at is job.restore_requested_at is None
    await app._process_commands()
    assert edit.await_count == 2
    args = edit.await_args.kwargs
    assert args["caption" if kind else "text"] == CHANNEL
    assert args["caption_entities" if kind else "entities"][0].type == "bold"
    operations = list(await pg_session.scalars(
        select(TelegramPostEditOperation).order_by(TelegramPostEditOperation.id)
    ))
    assert [(op.kind, op.status) for op in operations] == [
        ("publish", "undone"), ("undo" if reverse == vod_jobs.request_undo else "restore", "completed"),
    ]
    assert operations[1].before_text == operations[0].after_text
    assert operations[1].after_text == CHANNEL


@pytest.mark.parametrize("action", [vod_jobs.request_publish, vod_jobs.request_undo, vod_jobs.request_restore])
async def test_manual_edit_blocks_commands(pg_session, app, action):
    job = await schedule(pg_session, app)
    await app._process_job(job.id)
    app.bot.edit_message_text.assert_awaited_once()
    post = await pg_session.get(TelegramAnnouncement, job.announcement_id)
    post.manually_edited = True
    await command(pg_session, app, job, action)
    assert "вручную" in job.last_error
    app.bot.edit_message_text.assert_awaited_once()
    app.bot.edit_message_caption.assert_not_awaited()


@pytest.mark.parametrize("error,status", [([], "no_vod"), (service.VodLookupError("offline"), "failed"),
                                          (TimeoutError("offline"), "failed")])
async def test_retry_exhaustion(pg_session, app, error, status):
    job = await schedule(pg_session, app)
    service.fetch_vods_for_stream.side_effect = [error, error]
    for attempt, expected in enumerate(["waiting", status], start=1):
        await app._process_job(job.id)
        await pg_session.refresh(job)
        assert (job.status, job.attempts) == (expected, attempt)
        await pg_session.commit()
    await app._process_job(job.id)
    assert service.fetch_vods_for_stream.await_count == 2
    app.bot.edit_message_text.assert_not_awaited()


async def test_eventsub_reconnect_and_worker_restart(pg_session, app, monkeypatch):
    db = pg_session
    post = await announcements.record_post(
        db, chat_id=CHAT, message_id=7, media_kind=None, media_group_id=None,
        posted_at=START - timedelta(minutes=5), is_forward=False,
        text=CHANNEL, caption=None, entities=[],
    )
    await db.commit()
    clock = START
    monkeypatch.setattr(collector, "datetime", SimpleNamespace(now=lambda tz: clock.replace(tzinfo=UTC)))
    monkeypatch.setattr(collector.repository, "utcnow", lambda: clock)
    monkeypatch.setattr(collector.settings, "STREAM_RECONNECT_WINDOW_SECONDS", 300)
    monkeypatch.setattr(collector.settings, "STREAM_MIN_AGGREGATE_SECONDS", 60)
    monkeypatch.setattr(collector.sampler, "fetch_followers_count", AsyncMock(return_value=500))
    monkeypatch.setattr(collector.sampler, "fetch_live_stream_with_refresh", AsyncMock(return_value=None))
    monkeypatch.setattr("services.game_metadata_service.sync_runtime_category", AsyncMock(return_value=1))
    monkeypatch.setattr("pipeline.load.load_participants.sync_stream_participants_from_titles", AsyncMock())
    monkeypatch.setattr("pipeline.load.load_stream_games.sync_stream_tags", AsyncMock())
    for module in (collector, eventsub_service):
        monkeypatch.setattr(module, "get_logger", Mock(return_value=Mock()))
    monkeypatch.setattr(collector.repository, "logger", Mock())
    monkeypatch.setattr(archive, "logger", Mock())
    monkeypatch.setattr(archive, "_now", lambda: clock)
    snapshots = []

    def new_handler():
        handler = eventsub_service.EventSubService(Mock())
        runtime = handler.collector
        runtime.broadcaster_id = 42
        runtime.ensure_sampling_started = AsyncMock()
        runtime.ensure_watchdog_started = AsyncMock()
        runtime.add_online_listener(app.on_stream_started)
        runtime.add_finalize_listener(snapshots.append)
        runtime.add_finalize_listener(archive.ClipArchiveSyncWorker().on_stream_finalized)
        runtime.add_finalize_listener(app.on_stream_ended)
        return handler

    event = new_handler()
    for key in ("10", "11"):
        live = SimpleNamespace(id=key, started_at=clock, broadcaster=SimpleNamespace(name="demo"),
                               type="live", title="First", game_name="Game", game_id="42", viewer_count=100)
        event.fetch_live_stream_snapshot = AsyncMock(return_value=live)
        await event.on_stream_start(live)
        await event.on_stream_start(live)
        if key == "11":
            db.expire_all()
            pending = (await db.scalars(select(TelegramAnnouncementVod))).one()
            assert pending.check_at is None
            await db.commit()
            await app.process_due_jobs()
            service.fetch_vods_for_stream.assert_not_awaited()
        clock += timedelta(minutes=3)
        await event.collector.capture_runtime_sample(stream_snapshot=live)
        await event.on_stream_end(live)
        await event.on_stream_end(live)
        event.collector.logger.exception.assert_not_called()
        clock += timedelta(seconds=30)
    assert [s["stream_id"] for s in snapshots] == ["10", "11"]
    sid = (await db.scalars(select(Stream.id))).one()
    assert (await db.scalars(select(StreamRuntimeSession.stream_id))).one() == sid
    assert len((await db.scalars(select(StreamRuntimeSample.id))).all()) == 4
    assert (await db.scalars(select(ClipSyncJob.stream_id))).one() == sid
    db.expire_all()
    jobs = (await db.scalars(select(TelegramAnnouncementVod))).all()
    assert {(j.stream_id, j.announcement_id, j.stream_db_id) for j in jobs} == {
        ("10", post, sid), ("11", post, sid),
    }
    for job in jobs:
        assert job.check_at is not None
        job.check_at = START
    await db.commit()

    service.fetch_vods_for_stream.side_effect = lambda **kw: [
        dict(VODS[int(kw["stream_id"]) - 10], stream_id=kw["stream_id"])
    ]
    await app.process_due_jobs()
    service.logger.exception.assert_not_called()
    edits = app.bot.edit_message_text
    assert edits.await_count == 2
    links = edits.await_args.kwargs["entities"]
    assert {item.url for item in links if item.url} == {vod["url"] for vod in VODS}
    restarted = new_handler()
    await restarted.collector.bootstrap(42)
    assert restarted.collector.active_session is None
    fresh = fake_telegram()
    await fresh.on_stream_ended(snapshots[-1])
    await fresh.process_due_jobs()
    fresh.bot.edit_message_text.assert_not_awaited()
    fresh.bot.edit_message_caption.assert_not_awaited()
    service.logger.exception.assert_not_called()
    assert edits.await_count == 2
    assert service.fetch_vods_for_stream.await_count == 2
    assert (await db.scalars(select(ClipSyncJob.stream_id))).all() == [sid]
    assert list(await db.scalars(select(TelegramAnnouncementVod.status))) == ["edited", "edited"]
    assert sorted(await db.scalars(select(StreamRecording.twitch_stream_id))) == ["10", "11"]

    # Same visible text can hide different VOD links. Only the newest edit owns undo.
    first, last = (await db.scalars(select(TelegramPostEditOperation)
                                    .order_by(TelegramPostEditOperation.id))).all()
    first.after_text = last.after_text
    older = await db.get(TelegramAnnouncementVod, first.job_id)
    await command(db, fresh, older, vod_jobs.request_undo)
    assert older.last_error and older.status == "edited"
    fresh.bot.edit_message_text.assert_not_awaited()


@pytest.mark.parametrize("reason,expected", [("message is not modified", "edited"), ("denied", "edit_failed")])
async def test_bot_rejection(pg_session, app, reason, expected):
    job = await schedule(pg_session, app)
    app.bot.edit_message_text.side_effect = service.TelegramBadRequest(method=Mock(), message=reason)
    await app._process_job(job.id)
    await pg_session.refresh(job)
    assert job.status == expected
    assert bool(job.last_error) == (expected == "edit_failed")


async def test_no_vod_then_manual_publish(pg_session, app):
    job = await schedule(pg_session, app)
    service.fetch_vods_for_stream.side_effect = [[], TimeoutError("unavailable"), VODS]
    for message in ("VOD not found", "unavailable"):
        await command(pg_session, app, job, vod_jobs.request_publish)
        assert message in job.last_error
        app.bot.edit_message_text.assert_not_awaited()
    await command(pg_session, app, job, vod_jobs.request_publish)
    assert job.status == "edited" and not job.last_error
    app.bot.edit_message_text.assert_awaited_once()


async def test_manual_change_before_first_vod(pg_session, app):
    job = await schedule(pg_session, app)
    post = await pg_session.get(TelegramAnnouncement, job.announcement_id)
    post.manually_edited = True
    await pg_session.commit()
    await app._process_job(job.id)
    await pg_session.refresh(job)
    assert "вручную" in job.last_error
    app.bot.edit_message_text.assert_not_awaited()


async def expire(session, job):
    await session.refresh(job)
    job.claimed_at = START - edit_queue.LEASE
    await session.commit()
    await edit_queue.recover(session)


async def test_concurrent_auto_and_manual_workers_serialize_by_post(pg_session, app):
    job = await schedule(pg_session, app)
    other = TelegramAnnouncementVod(announcement_id=job.announcement_id, stream_id="11",
                                    stream_started_at=START, status="waiting", check_at=START)
    job.check_at = START
    pg_session.add(other)
    await pg_session.commit()
    entered, resume = asyncio.Event(), asyncio.Event()

    async def lookup(**kwargs):
        entered.set()
        await resume.wait()
        return VODS

    service.fetch_vods_for_stream.side_effect = lookup
    first = asyncio.create_task(app._process_job(job.id))
    try:
        await asyncio.wait_for(entered.wait(), timeout=3)
        assert not await vod_jobs.request_publish(pg_session, job.id)
        assert not await vod_jobs.request_restore(pg_session, other.id)
        await pg_session.commit()
        await fake_telegram().process_due_jobs()
        service.fetch_vods_for_stream.assert_awaited_once()
    finally:
        resume.set()
        await first
    app.bot.edit_message_text.assert_awaited_once()


async def test_manual_claim_survives_restart_and_blocks_competing_commands(pg_session, app):
    job = await schedule(pg_session, app)
    assert await vod_jobs.request_publish(pg_session, job.id)
    await pg_session.commit()
    assert not await vod_jobs.request_undo(pg_session, job.id)
    await pg_session.commit()
    await app._process_job(job.id)
    assert await edit_queue.reserve(pg_session, job.id, manual=True)
    await app._process_commands()
    service.fetch_vods_for_stream.assert_not_awaited()
    await expire(pg_session, job)
    await app._process_commands()
    await pg_session.refresh(job)
    assert job.status == "edited" and not job.claim_id and not job.publish_now_requested_at
    app.bot.edit_message_text.assert_awaited_once()


@pytest.mark.parametrize("action", ["publish", "undo", "restore"])
async def test_uncertain_remote_result_never_retried(pg_session, app, action):
    job = await schedule(pg_session, app)
    if action != "publish":
        await app._process_job(job.id)
    edit = app.bot.edit_message_text
    edit.reset_mock()
    edit.side_effect = TimeoutError("response lost after Telegram accepted the edit")
    await command(pg_session, app, job, getattr(vod_jobs, "request_" + action))
    assert job.status == "needs_review" and job.claim_id is None
    latest = await pg_session.scalar(select(TelegramPostEditOperation)
                                     .order_by(TelegramPostEditOperation.id.desc()))
    assert (latest.kind, latest.status) == (action, "needs_review")
    assert latest.before_text and latest.after_text
    assert not await vod_jobs.request_publish(pg_session, job.id)
    await pg_session.commit()
    await app.process_due_jobs()
    await app._process_commands()
    edit.assert_awaited_once()


async def test_cancellation_during_write_requires_review(pg_session, app):
    job = await schedule(pg_session, app)
    edit = app.bot.edit_message_text
    edit.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await command(pg_session, app, job, vod_jobs.request_publish)
    await pg_session.refresh(job)
    assert job.status == "needs_review" and job.claim_id is None
    await app._process_commands()
    await app.process_due_jobs()
    edit.assert_awaited_once()


async def test_late_telegram_response_cannot_overwrite_recovery(pg_session, app):
    job = await schedule(pg_session, app)

    async def slow_response(**kwargs):
        await expire(pg_session, job)
        assert job.status == "needs_review"

    app.bot.edit_message_text.side_effect = slow_response
    await app._process_job(job.id)
    await pg_session.refresh(job)
    assert job.status == "needs_review" and job.applied_at is None
    assert await pg_session.scalar(select(TelegramPostEditOperation.status)) == "needs_review"
    post = await pg_session.get(TelegramAnnouncement, job.announcement_id)
    assert not post.edited_text


async def test_expired_lookup_cannot_commit_after_new_owner(pg_session, app):
    job = await schedule(pg_session, app)
    newer = fake_telegram()

    async def delayed(**kwargs):
        await expire(pg_session, job)
        service.fetch_vods_for_stream.side_effect = None
        await newer._process_job(job.id)
        return VODS

    service.fetch_vods_for_stream.side_effect = delayed
    await app._process_job(job.id)
    app.bot.edit_message_text.assert_not_awaited()
    newer.bot.edit_message_text.assert_awaited_once()
    await pg_session.refresh(job)
    assert job.status == "edited"


async def test_one_broken_command_does_not_lose_the_rest(pg_session, app):
    first = await schedule(pg_session, app)
    post = await announcements.record_post(
        pg_session, chat_id=CHAT, message_id=8, media_kind=None, media_group_id=None,
        posted_at=START, is_forward=False, text=CHANNEL, caption=None, entities=[],
    )
    second = TelegramAnnouncementVod(announcement_id=post, stream_id="11",
                                     stream_started_at=START + timedelta(days=1), status="waiting")
    pg_session.add(second)
    await pg_session.flush()
    for job in (first, second):
        assert await vod_jobs.request_publish(pg_session, job.id)
    await pg_session.commit()
    app.bot.edit_message_text.side_effect = [TimeoutError(), None]
    service.fetch_vods_for_stream.side_effect = lambda **kw: [
        dict(VODS[int(kw["stream_id"]) - 10], stream_id=kw["stream_id"])
    ]
    await app._process_commands()
    await pg_session.refresh(first)
    await pg_session.refresh(second)
    assert (first.status, second.status) == ("needs_review", "edited")
    assert app.bot.edit_message_text.await_count == 2


async def test_cancellation_before_write_preserves_request(pg_session, app):
    job = await schedule(pg_session, app)
    assert await vod_jobs.request_publish(pg_session, job.id)
    await pg_session.commit()
    service.fetch_vods_for_stream.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await app._process_commands()
    await pg_session.refresh(job)
    assert job.publish_now_requested_at and not job.claim_id
    service.fetch_vods_for_stream.side_effect = None
    await app._process_commands()
    app.bot.edit_message_text.assert_awaited_once()


async def test_post_changed_while_checking_vod_is_not_overwritten(pg_session, app):
    job = await schedule(pg_session, app)

    async def changed(**kwargs):
        await announcements.touch_snapshots(pg_session, announcement_id=job.announcement_id,
                                            text="Operator edit", caption=None)
        await pg_session.commit()
        return VODS

    service.fetch_vods_for_stream.side_effect = changed
    await command(pg_session, app, job, vod_jobs.request_publish)
    app.bot.edit_message_text.assert_not_awaited()
    assert job.status == "edit_failed" and not job.claim_id
    assert job.check_at is None


async def test_legacy_conflicting_requests_are_reported_without_a_write(pg_session, app):
    job = await schedule(pg_session, app)
    job.restore_requested_at = job.publish_now_requested_at = START
    await pg_session.commit()
    await app._process_commands()
    await app.process_due_jobs()
    await pg_session.refresh(job)
    assert job.last_error and not job.restore_requested_at and not job.publish_now_requested_at
    assert await pg_session.scalar(select(TelegramPostEditOperation.status)) == "cancelled"
    app.bot.edit_message_text.assert_not_awaited()


async def test_failed_poll_is_retried_without_swallowing_cancellation(app, monkeypatch):
    sleep = AsyncMock()
    monkeypatch.setattr(service, "asyncio", SimpleNamespace(sleep=sleep))
    process = AsyncMock(side_effect=[RuntimeError("disconnected"), asyncio.CancelledError()])
    with pytest.raises(asyncio.CancelledError):
        await app._poll(1, process)
    assert process.await_count == 2 and sleep.await_count == 2
