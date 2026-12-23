"""Exercise the persistent queue with a fake bot and a private PostgreSQL cluster."""
from contextlib import closing
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import psycopg2
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from database.db import AsyncSessionLocal
from database.models import TelegramAnnouncement, TelegramAnnouncementVod, TelegramPostEditOperation
from telegram import announcements, service, vod_jobs

START = datetime(2026, 1, 5, 18)
CHANNEL = "https://twitch.tv/test_only"
CHAT = -1000000000000
VODS = [
    {"id": str(key), "url": f"https://www.twitch.tv/videos/{key}", "stream_id": "10"}
    for key in (101, 102)
]


@pytest.fixture
async def pg_session(pg_url, monkeypatch):
    # Nested service sessions commit independently. Use a fresh database per
    # test instead of nesting all their transactions on a single connection.
    name = "telegram_" + uuid4().hex
    with closing(psycopg2.connect(pg_url.replace("+asyncpg", ""))) as admin:
        admin.autocommit = True
        with admin.cursor() as cursor:
            cursor.execute(f"CREATE DATABASE {name} TEMPLATE postgres")
    engine = create_async_engine(
        pg_url.rsplit("/", 1)[0] + "/" + name,
        connect_args={"server_settings": {"lock_timeout": "1500ms"}},
    )
    monkeypatch.setattr(service, "AsyncSessionLocal", lambda: AsyncSessionLocal(bind=engine))
    try:
        async with AsyncSessionLocal(bind=engine) as session:
            yield session
    finally:
        await engine.dispose()


@pytest.fixture
def app(pg_session, monkeypatch):
    monkeypatch.setattr(service, "Bot", Mock(side_effect=AssertionError("No Telegram client allowed")))
    monkeypatch.setattr(service, "fetch_vods_for_stream", AsyncMock(return_value=VODS))
    monkeypatch.setattr(service, "logger", Mock())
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
    assert await pg_session.scalar(select(TelegramPostEditOperation.status)) == "undone"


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
