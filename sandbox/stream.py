"""Single-channel, offline EventSub simulator for the local worker."""
import asyncio
from collections import deque
from datetime import UTC, datetime, timedelta
import logging
from types import SimpleNamespace
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from backend.deps import CurrentActorDep
from database.db import AsyncSessionLocal
from database.models import (
    Stream, StreamRecording, StreamRuntimeBucket, StreamRuntimeSample, StreamRuntimeSession,
    StreamStatsJob, TwitchReward, TwitchRewardRedemption,
)
from runtime import repository
from runtime.aggregation_jobs import process_job
from runtime.collector import RuntimeStreamCollector
from services.authz_service import Capability
from services.eventsub_service import EventSubService
from services.recording_service import upsert_from_vod
from utils.time_utils import utc_now_naive

CHANNEL = SimpleNamespace(name="sandboxstreamer", id="990000002")
logger = logging.getLogger(__name__)


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["online", "update", "advance", "follow", "subscribe", "reward", "raid", "offline", "vod"]
    stream_id: str | None = None
    title: str = Field(default="Вечерний эфир", min_length=1, max_length=140)
    category: str = Field(default="Тихая гавань · 1", min_length=1, max_length=100)
    viewers: int = Field(default=35, ge=0, le=1000000, strict=True)
    raider: str = Field(default="sandboxraid", pattern=r"^[a-zA-Z0-9_]{1,25}$")
    reward: str = Field(default="Выбрать следующую игру", min_length=1, max_length=45)


class LocalCollector(RuntimeStreamCollector):
    """Use real runtime persistence, with local viewer and follower counters instead of Helix."""

    def __init__(self):
        super().__init__(None)
        self.broadcaster_id = int(CHANNEL.id)
        self.viewers = 0
        self.followers = 1000

    def _inferred_end_iso(self):
        # The manual stop is exact, even when the previous sample is a minute old.
        return datetime.now(UTC).isoformat()

    async def ensure_sampling_started(self, initial_stream=None):
        # The sandbox supervisor runs a single sampler under the event lock.
        pass

    async def _sync_runtime_category(self, **kwargs):
        # Finalization resolves the game by name. Never start external enrichment.
        pass

    async def capture_runtime_sample(self, stream_snapshot=None, reason="sample", **kwargs):
        active = self.active_session
        if not active:
            return
        async with AsyncSessionLocal.begin() as db:
            session = await db.get(StreamRuntimeSession, active["session_id"])
            if session.status != "collecting":
                raise HTTPException(409, "Эфир уже завершён")
            now = datetime.now(UTC)
            await repository.insert_sample(
                db, session=session, sampled_at=now, viewers=self.viewers, followers=self.followers,
                title=stream_snapshot.title if stream_snapshot else active["title_current"],
                category_name=stream_snapshot.game_name if stream_snapshot else active["category_name"],
                category_id=None, source=reason,
            )
        active["last_sample_at"] = now.isoformat()

    async def advance(self):
        # Keep timestamps in the past, so the real !время and chat clock still use UTC.
        # Shift in ascending order to avoid colliding with the preceding unique bucket.
        delta = timedelta(minutes=repository.BUCKET_MINUTES)
        async with AsyncSessionLocal.begin() as db:
            session = await db.get(StreamRuntimeSession, self.active_session["session_id"], with_for_update=True)
            stream = await db.get(Stream, session.stream_id)
            session.started_at -= delta
            stream.started_at -= delta
            if session.last_sample_at:
                session.last_sample_at -= delta
            for model, column in ((StreamRuntimeSample, StreamRuntimeSample.sampled_at),
                                  (StreamRuntimeBucket, StreamRuntimeBucket.bucket_start)):
                rows = await db.scalars(select(model).where(model.stream_session_id == session.id).order_by(column))
                for row in rows:
                    if isinstance(row, StreamRuntimeSample):
                        row.sampled_at -= delta
                    else:
                        row.bucket_start -= delta
                        row.bucket_end -= delta
                    await db.flush()
        await self.capture_runtime_sample(reason="sandbox.advance")


class LocalEvents(EventSubService):
    def __init__(self, chat):
        super().__init__(None)
        self.collector = LocalCollector()
        self.chat = chat
        self.shoutout = None

    async def fetch_live_stream_snapshot(self):
        return self.live

    async def announce_game_change(self, game_name):
        self.chat.append("bot", "Бот", f"Новая категория · {game_name}")

    async def send_shoutout(self, to_broadcaster_id, to_broadcaster_login):
        self.shoutout = to_broadcaster_login
        self.chat.append("bot", "Бот", f"Спасибо за рейд, @{to_broadcaster_login}!")


async def redeem(actor, title):
    now = utc_now_naive()
    async with AsyncSessionLocal.begin() as db:
        reward = await db.scalar(select(TwitchReward).where(
            TwitchReward.streamer_id == 2, TwitchReward.title == title,
            TwitchReward.twitch_reward_id.like("sandbox-%"),
        ).limit(1))
        if reward is None:
            reward = TwitchReward(streamer_id=2, twitch_reward_id="sandbox-" + uuid4().hex,
                                  title=title, cost=100, is_enabled=True, created_at=now)
            db.add(reward)
            await db.flush()
        db.add(TwitchRewardRedemption(
            reward_id=reward.id, user_id=actor.user_id, streamer_id=2,
            twitch_redemption_id=uuid4().hex, redeemed_at=now, fulfilled_at=now, status="FULFILLED",
        ))


class StreamSimulator:
    def __init__(self, chat):
        self.events = LocalEvents(chat)
        self.collector = self.events.collector
        self.lock = asyncio.Lock()
        self.log = deque(maxlen=60)
        self.state = {"live": False, "stream_id": None}

    async def restore(self):
        async with AsyncSessionLocal() as db:
            session = await db.scalar(select(StreamRuntimeSession).where(
                StreamRuntimeSession.broadcaster_id == int(CHANNEL.id),
                StreamRuntimeSession.twitch_stream_id.like("sandbox-%"),
            ).order_by(StreamRuntimeSession.id.desc()).limit(1))
            if not session:
                return
            snapshot = await repository.build_session_snapshot(db, session)
            live = session.status == "collecting"
            self.collector.active_session = snapshot if live else None
            viewers, followers = await repository.get_latest_sample_values(db, session.stream_id)
            self.collector.viewers = viewers or 0
            self.collector.followers = followers if followers is not None else 1000
            self.events.channel_state = dict(title=snapshot["title_current"],
                                             category_name=snapshot["category_name"], category_id=None)
            recording = await db.scalar(select(StreamRecording.id).where(
                StreamRecording.stream_id == session.stream_id, StreamRecording.is_available.is_(True)))
            self.state = dict(
                live=live, stream_id=session.twitch_stream_id, status=session.status,
                started_at=snapshot["started_at"], ended_at=snapshot["ended_at"],
                title=snapshot["title_current"], category=snapshot["category_name"],
                viewers=self.collector.viewers, followers=self.collector.followers,
                peak=max((s["viewer_count"] for s in snapshot["metrics"]["viewer_samples"]), default=0),
                samples=session.samples_count, vod=recording, stream_db_id=session.stream_id,
                segments=[s["category_name"] for s in snapshot["game_segments"]][-10:],
            )

    def note(self, event, description):
        self.log.appendleft(dict(event=event, text=description, time=datetime.now(UTC).isoformat()))
        self.events.chat.note(description)

    async def start(self, body):
        # An explicit new broadcast must not be merged with a recent one as a reconnect.
        now = datetime.now(UTC)
        uid = "sandbox-" + uuid4().hex
        async with AsyncSessionLocal.begin() as db:
            db.add(Stream(external_id=uid, title=body.title, started_at=now.replace(tzinfo=None),
                          created_at=utc_now_naive()))
        self.collector.viewers = body.viewers
        self.events.live = SimpleNamespace(id=uid, broadcaster=CHANNEL, type="live", started_at=now,
                                           title=body.title, game_name=body.category, game_id=None)
        await self.events.dispatch("stream_start", self.events.live)
        self.note("stream.online", f"Начался эфир «{body.title}» · {body.category}")

    async def finish(self):
        await self.events.dispatch("stream_end", SimpleNamespace(broadcaster=CHANNEL))
        self.note("stream.offline", "Эфир завершён")
        async with AsyncSessionLocal.begin() as db:
            job = await db.scalar(select(StreamStatsJob).where(
                StreamStatsJob.stream_id == self.state["stream_db_id"], StreamStatsJob.status == "pending",
            ).with_for_update())
            if job:
                # Run only this broadcast's aggregation, without waiting for the production delay.
                await process_job(db, job)

    async def vod(self):
        async with AsyncSessionLocal.begin() as db:
            stream = await db.get(Stream, self.state["stream_db_id"])
            await upsert_from_vod(db, stream_id=stream.id, vod={
                "id": str(9000000000 + stream.id), "stream_id": stream.external_id,
                "title": stream.title, "created_at": repository.iso_utc(stream.started_at),
                "duration": f"{stream.duration_minutes or 0}m", "view_count": 0,
                "url": f"http://127.0.0.1:15174/api/sandbox/vod/{stream.id}",
            })
        self.note("video.available", "Тестовая запись появилась в разделе «Медиа»")

    async def apply(self, body, actor):
        if self.lock.locked():
            raise HTTPException(409, "Дождитесь завершения предыдущего события")
        async with self.lock:
            await self.apply_locked(body, actor)

    async def apply_locked(self, body, actor):
        """The caller holds the channel lock for a single event or a complete scenario."""
        action = body.action
        if action in ("follow", "subscribe", "reward"):
            if not actor.can_write:
                raise HTTPException(403, "Запись недоступна")
        elif not actor.can(Capability.ADMIN_COMMANDS):
            raise HTTPException(403, "Управление эфиром доступно администраторам")
        if body.stream_id != self.state["stream_id"]:
            raise HTTPException(409, "Состояние канала изменилось. Обновите панель")
        if action == "online":
            if self.state["live"]:
                raise HTTPException(409, "Эфир уже идёт")
        elif action == "vod":
            if self.state.get("status") not in ("aggregated", "finalized") or self.state["vod"]:
                raise HTTPException(409, "Нужен завершённый эфир без записи")
        elif not self.state["live"]:
            raise HTTPException(409, "Сначала запустите эфир")
        try:
            await self.dispatch(body, actor)
        finally:
            await self.restore()

    async def dispatch(self, body, actor):
        action = body.action
        who = actor.display_name or actor.login
        if action == "online":
            await self.start(body)
        elif action == "offline":
            await self.finish()
        elif action == "vod":
            await self.vod()
        elif action == "update":
            if (body.title, body.category) != (self.state["title"], self.state["category"]):
                await self.events.dispatch("channel_update", SimpleNamespace(
                    broadcaster=CHANNEL, title=body.title, category_name=body.category, category_id=None,
                ))
            self.collector.viewers = body.viewers
            await self.collector.capture_runtime_sample(reason="sandbox.viewers")
            self.note("channel.update", f"{body.title} · {body.category} · зрителей {body.viewers}")
        elif action == "advance":
            await self.collector.advance()
            self.note("sandbox.advance", "К длительности эфира добавлено 10 минут")
        elif action == "follow":
            await self.events.dispatch("follow", SimpleNamespace(
                broadcaster=CHANNEL, user=SimpleNamespace(name=who, id=actor.twitch_user_id),
                followed_at=datetime.now(UTC),
            ))
            self.collector.followers += 1
            await self.collector.capture_runtime_sample(reason="sandbox.follow")
            self.note("channel.follow", f"{who} теперь следит за каналом")
        elif action == "subscribe":
            self.note("channel.subscribe", f"{who} оформил тестовую подписку")
        elif action == "reward":
            await redeem(actor, body.reward)
            self.note("reward.add", f"{who} выбрал награду «{body.reward}»")
        elif action == "raid":
            if not body.viewers or self.collector.viewers + body.viewers > 1000000:
                raise HTTPException(422, "Рейд должен добавить зрителей в пределах лимита 1 000 000")
            self.events.shoutout = None
            await self.events.dispatch("raid", SimpleNamespace(
                from_broadcaster=SimpleNamespace(name=body.raider, id="990000099"),
                to_broadcaster=CHANNEL, viewer_count=body.viewers,
            ))
            self.collector.viewers += body.viewers
            await self.collector.capture_runtime_sample(reason="sandbox.raid")
            result = "благодарность отправлена" if self.events.shoutout else "без благодарности"
            self.note("channel.raid", f"Рейд от {body.raider} · +{body.viewers} · {result}")

    async def sample_loop(self):
        while True:
            await asyncio.sleep(60)
            async with self.lock:
                if self.state["live"]:
                    try:
                        await self.collector.capture_runtime_sample(reason="sampling.loop")
                        await self.restore()
                    except Exception:
                        logger.exception("Local sampling failed")

    def mount(self, app):
        @app.get("/api/sandbox/stream")
        async def status():
            return {**self.state, "log": list(self.log)}

        @app.post("/api/sandbox/stream")
        async def event(body: Event, actor: CurrentActorDep):
            await self.apply(body, actor)
            return await status()

        @app.get("/api/sandbox/vod/{stream_id}", response_class=PlainTextResponse)
        async def video(stream_id: int):
            async with AsyncSessionLocal() as db:
                stream = await db.scalar(select(Stream).join(
                    StreamRecording, StreamRecording.stream_id == Stream.id,
                ).where(Stream.id == stream_id, Stream.external_id.like("sandbox-%"),
                        Stream.ended_at.is_not(None), StreamRecording.is_available.is_(True)))
                if not stream:
                    raise HTTPException(404)
                return f"Sandbox · {stream.title} · {stream.duration_minutes} мин. Видеофайл не создавался."
