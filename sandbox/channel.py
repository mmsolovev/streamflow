"""Local channel for Sandbox. No Telegram client, credentials or polling."""
import asyncio
from datetime import UTC
import logging
from typing import Literal

from aiogram.types import Message
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from backend.deps import EditorDep
from backend.routers import telegram_post_edit
from database.db import AsyncSessionLocal
from database.models import (
    Stream, StreamRecording, TelegramAnnouncement as Post, TelegramAnnouncementVod as Job,
    TelegramPostEditOperation as Operation,
)
from telegram import announcements, edit_queue, handlers, post_edit_store
from telegram.entities import utf16_length
from telegram.matcher import build_channel_link_matcher
from telegram.service import TelegramService
from utils.time_utils import utc_now_naive

CHAT = -1000000000001
LINK = "https://twitch.tv/sandboxstreamer"
logger = logging.getLogger(__name__)


async def local_vod(stream_id):
    async with AsyncSessionLocal() as db:
        row = await db.scalar(select(StreamRecording).join(Stream, Stream.id == StreamRecording.stream_id)
                              .where(Stream.external_id == stream_id, Stream.external_id.like("sandbox-%"),
                                     StreamRecording.is_available.is_(True),
                                     StreamRecording.url.like("http://127.0.0.1:15174/api/sandbox/vod/%")))
        if not row:
            return None
        return dict(id=row.twitch_video_id, stream_id=stream_id, url=row.url, title=row.title,
                    duration=f"{row.duration_minutes or 0}m", duration_minutes=row.duration_minutes,
                    created_at=row.recorded_at, view_count=row.views_count)


class LocalEdits:
    """Acknowledge only synthetic edits. edit_queue.complete persists the result and history."""

    async def edit_message_text(self, *, chat_id, **kwargs):
        if chat_id != CHAT:
            raise ValueError("Only the virtual channel is allowed")

    edit_message_caption = edit_message_text


class LocalService(TelegramService):
    def __init__(self, lookup):
        super().__init__(enabled=True, token="", channel_id=CHAT)
        self.lookup = lookup
        self.matcher = build_channel_link_matcher(LINK, ["twitch.tv"])
        self.bot = LocalEdits()
        self._http = object()  # Non-network sentinel for the queue readiness check.

    async def start(self):
        raise RuntimeError("Telegram polling is disabled in Sandbox")

    async def _lookup(self, session, job):
        await session.commit()
        try:
            vod = await self.lookup(job.stream_id)
            return [vod] if vod else []
        finally:
            await edit_queue.verify(session, job)


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=4096)
    media: Literal["text", "video"] = "text"
    message_id: int | None = Field(default=None, gt=0)
    previous: str | None = Field(default=None, max_length=4096)


async def receive(body, *, posted_at=None):
    async with AsyncSessionLocal() as db:
        if body.message_id:
            post = await announcements.get_by_chat_message(db, chat_id=CHAT, message_id=body.message_id)
            if post is None:
                raise HTTPException(404, "Пост не найден")
            if announcements.snapshot_of(post)[0] != body.previous:
                raise HTTPException(409, "Пост изменился. Заново откройте его для правки")
            if body.previous == body.text:
                return  # Preserve hidden links on an unchanged post.
            message_id, date, media = post.message_id, post.posted_at, post.media_kind
        else:
            last = await db.scalar(select(func.max(Post.message_id)).where(Post.chat_id == CHAT))
            message_id, date = (last or 0) + 1, posted_at or utc_now_naive()
            media = "video" if body.media == "video" else None
    if utf16_length(body.text) > (1024 if media else 4096):
        raise HTTPException(422, "Слишком длинный текст или подпись")
    content = {"text": body.text}
    if media:
        content = dict(caption=body.text, video=dict(file_id="demo", file_unique_id="demo",
                                                     width=640, height=360, duration=10))
    message = Message(message_id=message_id, date=date.replace(tzinfo=UTC),
                      chat={"id": CHAT, "type": "channel"}, **content)
    if body.message_id:
        await handlers.on_edited_channel_post(message)
    else:
        await handlers.on_channel_post(message)
    async with AsyncSessionLocal() as db:
        saved = await announcements.get_by_chat_message(db, chat_id=CHAT, message_id=message_id)
        if not saved or announcements.snapshot_of(saved)[0] != body.text:
            raise HTTPException(409, "Не удалось сохранить пост. Обновите канал")
        return saved.id


def preview(post):
    text, entities = announcements.snapshot_of(post)
    return dict(id=post.id, message_id=post.message_id, text=text, media=post.media_kind,
                status=post.status, links=[e["url"] for e in entities if e.get("url")])


async def state():
    async with AsyncSessionLocal() as db:
        posts = await db.scalars(select(Post).where(Post.chat_id == CHAT).order_by(Post.id.desc()).limit(20))
        jobs = await db.scalars(select(Job).where(Job.stream_id.like("sandbox-%")).order_by(Job.id.desc()).limit(10))
        operations = await db.scalars(select(Operation).join(Post, Operation.announcement_id == Post.id)
                                      .where(Post.chat_id == CHAT).order_by(Operation.id.desc()).limit(15))
        settings = await post_edit_store.get_settings(db)
        return dict(
            enabled=settings.enabled, delay=settings.delay_seconds,
            posts=[preview(post) for post in posts],
            jobs=[dict(id=j.id, post=j.announcement_id, stream=j.stream_db_id,
                       status=edit_queue.display_status(j), attempts=j.attempts, error=j.last_error,
                       check_at=j.check_at.replace(tzinfo=UTC) if j.check_at else None) for j in jobs],
            log=[dict(id=o.id, job=o.job_id, kind=o.kind, status=o.status,
                      time=o.created_at.replace(tzinfo=UTC)) for o in operations],
        )


class Channel:
    def __init__(self, simulator, lookup=local_vod):
        self.lock = asyncio.Lock()
        self.service = LocalService(lookup)
        simulator.collector.add_online_listener(self.online)
        simulator.collector.add_finalize_listener(self.offline)

    async def online(self, snapshot):
        async with self.lock:
            await self.service.on_stream_started(snapshot)

    async def offline(self, snapshot):
        async with self.lock:
            await self.service.on_stream_ended(snapshot)

    async def run(self):
        while True:
            try:
                async with self.lock:
                    await self.service._process_commands()
                    await self.service.process_due_jobs()
            except Exception:
                logger.exception("Virtual channel queue failed")
            await asyncio.sleep(3)

    def mount(self, app):
        async def local_lookup():
            return self.service.lookup

        app.dependency_overrides[telegram_post_edit.vod_lookup] = local_lookup

        @app.get("/api/sandbox/telegram")
        async def channel(actor: EditorDep):
            return await state()

        @app.post("/api/sandbox/telegram")
        async def change(body: Change, actor: EditorDep):
            async with self.lock:
                await receive(body)
                return await state()

        @app.post("/api/sandbox/telegram/check/{job_id}")
        async def check(job_id: int, actor: EditorDep):
            return await self.check(job_id)

    async def check(self, job_id, *, expected_post=None):
        async with self.lock:
            async with AsyncSessionLocal.begin() as db:
                job = await db.get(Job, job_id, with_for_update=True)
                if not job or not job.stream_id.startswith("sandbox-"):
                    raise HTTPException(404, "Задача не найдена")
                if expected_post is not None:
                    if job.announcement_id != expected_post:
                        raise HTTPException(409, "Выбран другой анонс. Проверьте очередь Telegram")
                    if job.status == "edited":
                        return await state()
                if (job.status not in ("waiting", "pending_selection") or not job.check_at
                        or edit_queue.busy(job) or not (await post_edit_store.get_settings(db)).enabled):
                    raise HTTPException(409, "Задача не ожидает автоматической проверки")
                job.check_at = utc_now_naive()
            await self.service._process_job(job_id, scheduled=True)
            return await state()
