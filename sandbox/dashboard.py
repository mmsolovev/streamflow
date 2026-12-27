"""Control room mounted exclusively by the local supervisor."""
from collections import deque
from datetime import UTC, datetime
import os
import time
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, text

from backend.deps import AdminDep, OptionalActorDep, SessionDep
from database.db import AsyncSessionLocal
from database.models import TelegramAnnouncementVod as Job, TelegramPostEditOperation as Operation
from sandbox.channel import Change, LINK, receive
from sandbox.stream import Event
from services import runtime
from services.authz_service import Capability
from telegram import edit_queue, post_edit_store


class Run(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["broadcast", "catalog"]
    stream_id: str | None = None


class Dashboard:
    def __init__(self, simulator, channel, sources):
        self.stream = simulator
        self.channel = channel
        self.sources = sources
        self.started = time.monotonic()
        self.running = None
        self.history = deque(maxlen=30)

    def note(self, message, error=False):
        self.history.appendleft(dict(time=datetime.now(UTC).isoformat(), text=message, error=error))

    async def broadcast(self, actor, expected):
        if not actor.can(Capability.EDIT_TABLES):
            raise HTTPException(403, "Нет доступа к анонсам")
        stream = self.stream
        if stream.lock.locked() or stream.state["live"]:
            raise HTTPException(409, "Эфир уже идёт или обрабатывается событие")
        async with stream.lock:
            async with AsyncSessionLocal() as db:
                if not (await post_edit_store.get_settings(db)).enabled:
                    raise HTTPException(409, "Включите автопроверку VOD в настройках Telegram")
            await stream.apply_locked(Event(action="online", stream_id=expected, title="Проверка анонса"), actor)
            uid = stream.state["stream_id"]
            await stream.apply_locked(Event(action="advance", stream_id=uid), actor)
            # Anchor the synthetic announcement to the simulated clock, not the wall clock.
            started = datetime.fromisoformat(stream.state["started_at"]).astimezone(UTC).replace(tzinfo=None)
            async with self.channel.lock:
                post = await receive(Change(text=f"Проверка анонса · {LINK}"), posted_at=started)
            await stream.apply_locked(Event(action="offline", stream_id=uid), actor)
            await stream.apply_locked(Event(action="vod", stream_id=uid), actor)
            async with AsyncSessionLocal() as db:
                job_id = await db.scalar(select(Job.id).where(Job.stream_id == uid))
            if not job_id:
                raise HTTPException(409, "Эфир завершён, но задача Telegram не найдена")
            result = await self.channel.check(job_id, expected_post=post)
            job = next((item for item in result["jobs"] if item["id"] == job_id), None)
            if not job or job["status"] != "edited":
                reason = job and job["error"]
                raise HTTPException(409, f"VOD создан. Проверьте задачу #{job_id} в Telegram. {reason or ''}".strip())
            return f"Эфир #{stream.state['stream_db_id']} завершён. Ссылка на VOD добавлена в тестовый анонс."

    async def run(self, body, actor):
        if self.running:
            raise HTTPException(409, "Другой сценарий уже запущен")
        self.running = body.action
        try:
            if body.action == "broadcast":
                result = await self.broadcast(actor, body.stream_id)
            else:
                imported = await self.sources.run("import")
                self.note(imported)
                result = await self.sources.run("export")
            self.note(result)
            return {"message": result}
        except HTTPException as exc:
            self.note(exc.detail["message"] if isinstance(exc.detail, dict) else exc.detail, True)
            raise
        except Exception:
            self.note("Ошибка сценария. Подробности в терминале Sandbox.", True)
            raise
        finally:
            self.running = None

    async def snapshot(self, db, actor):
        admin = bool(actor and actor.can(Capability.ADMIN_COMMANDS))
        editor = bool(actor and actor.can(Capability.EDIT_TABLES))
        chat = self.stream.events.chat
        stream = self.stream.state
        events = []

        def add(source, at, message, error=False):
            events.append(dict(source=source, time=at, text=message, error=error))

        notices = {row["text"] for row in self.stream.log}
        for row in list(chat.history)[-60:]:
            if row["kind"] != "system" or row["text"] not in notices:
                add("chat", row["time"], f"{row['name']} · {row['text']}")
        for row in self.stream.log:
            add("stream", row["time"], row["text"])
        if admin:
            for item in self.sources.history:
                add("sources", item["time"], f"{item['provider'].upper()} · {item['action']} · "
                    f"{item['result']} · {item['ms']} мс", item["result"] not in ("pending", "ok"))
            for row in self.history:
                add("scenario", row["time"], row["text"], row["error"])
        job = None
        if editor:
            latest = await db.scalar(select(Job).order_by(Job.id.desc()).limit(1))
            if latest:
                job = dict(id=latest.id, status=edit_queue.display_status(latest), error=latest.last_error)
            rows = await db.execute(select(Operation.created_at, Operation.job_id, Operation.kind, Operation.status)
                                    .order_by(Operation.id.desc()).limit(20))
            for at, key, kind, status in rows:
                if at:
                    add("telegram", at.replace(tzinfo=UTC).isoformat(),
                        f"#{key} · {kind} · {status}", status == "failed")
        version = await db.scalar(text("SHOW server_version"))
        return dict(
            profile=os.environ["SANDBOX_PROFILE"], postgres=version.split()[0],
            uptime=int(time.monotonic() - self.started), actor=actor.user_id if actor else 0,
            admin=admin, editor=editor, running=self.running if admin else None,
            chat=dict(enabled=runtime.BOT_ENABLED, pending=chat.running, messages=len(chat.history)),
            stream=stream, job=job,
            sources=dict(running=self.sources.running, rows=len(self.sources.sheet),
                         rules=self.sources.scenarios, games=self.sources.games) if admin else None,
            events=sorted(events, key=lambda row: row["time"], reverse=True),
        )

    def mount(self, app):
        @app.get("/api/sandbox/dashboard")
        async def summary(db: SessionDep, actor: OptionalActorDep):
            return await self.snapshot(db, actor)

        @app.post("/api/sandbox/dashboard")
        async def start(body: Run, actor: AdminDep):
            return await self.run(body, actor)
