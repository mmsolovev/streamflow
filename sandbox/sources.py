"""Provider scenarios exist only inside the isolated Sandbox worker."""
import asyncio
from collections import deque
from datetime import UTC, datetime
from time import monotonic
from typing import Literal, get_args

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from backend.deps import AdminDep
from database.db import AsyncSessionLocal
from database.models import GameMetadataHLTB, GameMetadataIGDB
from pipeline.ingest.igdb_api import IGDBSearchBusy, IGDBSearchUnavailable
from pipeline.orchestrator.catalog_import import ImportExpired
from sandbox import fixtures
from sandbox.channel import local_vod
from sandbox.chat import local_bans, local_gpt, local_hltb
from telegram.vod_service import VodLookupError

Provider = Literal["twitch", "igdb", "hltb", "gpt", "sheets"]
Mode = Literal["ok", "429", "503", "timeout"]


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    mode: Mode = "ok"
    delay_ms: int = Field(default=0, ge=0, le=3000, strict=True)
    once: bool = False


class Failure(Exception):
    def __init__(self, provider, mode):
        self.mode = mode
        super().__init__(f"Sandbox · {provider.upper()} · {mode}")


class Sources:
    def __init__(self):
        self.scenarios = {key: Scenario() for key in get_args(Provider)}
        self.history = deque(maxlen=60)
        self.sequence = 0
        self.sheet = []
        self.games = []
        self.names = {}
        self.running = None

    async def call(self, provider, action):
        scenario = self.scenarios[provider]
        # Consume a single failure before yielding, including under concurrent requests.
        if scenario.once:
            self.scenarios[provider] = Scenario()
        self.sequence += 1
        start = monotonic()
        event = dict(id=self.sequence, provider=provider, action=action,
                     time=datetime.now(UTC).isoformat(), result="pending", ms=0)
        self.history.appendleft(event)
        try:
            await asyncio.sleep(scenario.delay_ms / 1000)
            if scenario.mode == "timeout":
                await asyncio.sleep(1)
            event["result"] = scenario.mode
            if scenario.mode != "ok":
                raise Failure(provider, scenario.mode)
        except asyncio.CancelledError:
            event["result"] = "cancelled"
            raise
        finally:
            event["ms"] = round((monotonic() - start) * 1000)

    async def recap_lookup(self, resource, ids):
        if not ids:
            return {}
        try:
            await self.call("twitch", "Итоги года · " + resource)
        except Failure as error:
            raise RuntimeError(str(error)) from error
        if resource == "users":
            return {uid: {"profile_image_url": "/sandbox/avatar.svg"} for uid in ids}
        if resource != "clips":
            raise ValueError(resource)
        from database.models import Clip, User

        async with AsyncSessionLocal() as session:
            rows = await session.execute(
                select(Clip.external_id, Clip.title, User.id, User.twitch_user_id)
                .join(User, Clip.creator_user_id == User.id)
                .where(Clip.external_id.in_(ids))
            )
            return {
                key: dict(title=title, url="/dev#" + key, creator_id=twitch_id,
                          creator_name=f"Зритель {uid}")
                for key, title, uid, twitch_id in rows
            }

    async def vod(self, stream_id):
        try:
            await self.call("twitch", "Поиск VOD")
        except Failure as error:
            raise VodLookupError(str(error)) from error
        return await local_vod(stream_id)

    async def gpt(self, question):
        await self.call("gpt", "Ответ в чате")
        return await local_gpt(question)

    async def hltb(self, game):
        try:
            await self.call("hltb", "Команда чата")
        except Failure:
            return "Сервис HowLongToBeat сейчас недоступен"
        return await local_hltb(game)

    async def duration(self, query):
        try:
            await self.call("hltb", "Поиск по названию")
        except Failure:
            return None, False
        return fixtures.entry(query), True

    async def duration_id(self, hltb_id):
        try:
            await self.call("hltb", "Поиск по ID")
        except Failure:
            return None
        async with AsyncSessionLocal() as db:
            name = await db.scalar(select(GameMetadataHLTB.hltb_name)
                                   .where(GameMetadataHLTB.hltb_id == str(hltb_id)))
        return fixtures.entry(name or f"HLTB {hltb_id}", hltb_id)

    async def search(self, query):
        try:
            await self.call("igdb", "Поиск рекомендаций")
        except Failure as error:
            if error.mode == "429":
                raise IGDBSearchBusy from error
            raise IGDBSearchUnavailable from error
        matches = [fixtures.metadata(title, key) for key, title in fixtures.TITLES.items()
                   if query.casefold() in title.casefold()]
        return matches or [self.remember(query)]

    def remember(self, query):
        meta = fixtures.metadata(query)
        if len(self.names) >= 200:
            self.names.pop(next(iter(self.names)))
        self.names[meta.source_game_id] = query
        return meta

    async def recommendation(self, query):
        try:
            await self.call("igdb", "Новая рекомендация")
        except Failure:
            return None
        return self.remember(query)

    async def by_id(self, igdb_id):
        await self.call("igdb", "Карточка игры")
        key = str(igdb_id)
        async with AsyncSessionLocal() as db:
            name = await db.scalar(select(GameMetadataIGDB.igdb_name).where(GameMetadataIGDB.igdb_id == key))
        title = name or fixtures.TITLES.get(key) or self.names.get(key)
        return fixtures.metadata(title or f"IGDB {key}", key)

    async def selected(self, igdb_id):
        try:
            return await self.by_id(igdb_id)
        except Failure:
            return None

    def bindings(self):
        # Only installed in the isolated worker. Tests use monkeypatch for the same bindings.
        from backend.routers import recommendations
        from commands import gpt, hltb
        from services import game_metadata_service as games, hltb_service as times, recommendations_service as rec
        from services import recap_service, twitch_ban_service

        return (
            (recap_service, "lookup", self.recap_lookup),
            (twitch_ban_service, "sync_user_twitch_ban", local_bans),
            (gpt, "ask_gpt", self.gpt),
            (hltb, "get_hltb_info", self.hltb),
            (times, "_search_hltb_with_retries", self.duration),
            (times, "_fetch_hltb_entry_by_id", self.duration_id),
            (times, "fetch_igdb_metadata", self.recommendation),
            (games, "fetch_igdb_metadata_by_id", self.by_id),
            (games, "fetch_igdb_metadata_by_slug", self.recommendation),
            (games, "fetch_igdb_metadata", self.recommendation),
            (recommendations, "search_recommendation_candidates", self.search),
            (rec, "fetch_recommendation_metadata", self.recommendation),
            (rec, "fetch_igdb_metadata_by_id", self.selected),
        )

    def state(self):
        return dict(scenarios=self.scenarios, log=list(self.history), running=self.running, games=self.games,
                    sheet=[dict(title=row[2], rank=row[3], hours=row[4], hltb=row[5]) for row in self.sheet])

    async def run(self, action):
        if self.running:
            raise HTTPException(409, "Дождитесь текущей операции")
        self.running = action
        try:
            if action == "import":
                self.games, message = await fixtures.import_games(self.call)
                return message
            rows = await fixtures.sheet_rows()
            await self.call("sheets", "Запись таблицы игр")
            self.sheet = rows
            return f"В локальной таблице строк — {len(rows)}."
        except Failure as error:
            code = 504 if error.mode == "timeout" else int(error.mode)
            raise HTTPException(code, {"code": "sandbox_provider", "message": str(error)},
                                headers={"Retry-After": "2"} if code == 429 else None) from error
        except (fixtures.CatalogBusy, IntegrityError, ImportExpired) as error:
            raise HTTPException(409, "Каталог занят или найдена конфликтующая привязка игры") from error
        finally:
            self.running = None

    def mount(self, app):
        @app.get("/api/sandbox/sources")
        async def read(actor: AdminDep):
            return self.state()

        @app.put("/api/sandbox/sources/{provider}")
        async def configure(provider: Provider, body: Scenario, actor: AdminDep):
            if self.running:
                raise HTTPException(409, "Дождитесь текущей операции")
            self.scenarios[provider] = body
            return self.state()

        @app.post("/api/sandbox/sources/{action}")
        async def execute(action: Literal["import", "export", "reset"], actor: AdminDep):
            if action == "reset":
                if self.running:
                    raise HTTPException(409, "Дождитесь текущей операции")
                self.scenarios = {key: Scenario() for key in self.scenarios}
                return {"message": "Все источники снова доступны"}
            return {"message": await self.run(action)}
