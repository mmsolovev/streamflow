import os
from pathlib import Path

import services.runtime as runtime
from services import twitch_http
from pipeline.ingest.igdb_api import igdb_pool
from services.token_service import save_twitchio_refresh

import config.settings as settings
from twitchio.ext import commands
from twitchio.ext.commands.exceptions import CommandNotFound

from core.context import SafeContext
from core.registry import load_commands

from database.db import AsyncSessionLocal
from runtime.aggregation_jobs import StatsAggregationWorker
from services.chat_log_service import ChatLogService
from services.chatter_presence_service import ChatterPresenceSyncWorker
from services.vip_steal_service import VipStealWorker
from services.seventv_service import SevenTvWorker
from services.command_usage_service import ensure_bot_commands
from services.deferred_service import RecommendationSheetsSyncScheduler
from services.eventsub_service import EventSubService
from services.clip_archive_sync_service import ClipArchiveSyncWorker
from services.recording_archive_sync_service import RecordingArchiveSyncWorker
from telegram.service import TelegramService


class Bot(commands.Bot):
    def __init__(self):
        super().__init__(
            client_id=settings.CLIENT_ID,
            client_secret=settings.CLIENT_SECRET,
            bot_id=settings.BOT_ID,
            prefix=settings.BOT_PREFIX,
            case_insensitive=True,
        )

        self.commands_loaded = False
        self.eventsub_service = EventSubService(self)
        self.recommendation_sheets_sync_scheduler = RecommendationSheetsSyncScheduler()
        self.telegram_service = TelegramService()
        self.stats_aggregation_worker = StatsAggregationWorker()
        self.clip_archive_sync_worker = ClipArchiveSyncWorker()
        self.recording_archive_sync_worker = RecordingArchiveSyncWorker()
        self.chat_log_service = ChatLogService()
        self.chatter_presence_sync_worker = ChatterPresenceSyncWorker()
        self.vip_steal_worker = VipStealWorker()
        self.seventv_worker = SevenTvWorker()

        # Правка анонсов вешается на финализацию runtime-сессии, а не на
        # stream.offline: так покрываются ещё и superseded/recovered-сценарии
        # после краша трансляции, где отдельного события окончания не было.
        self.eventsub_service.collector.add_finalize_listener(
            self.telegram_service.on_stream_ended
        )
        self.eventsub_service.collector.add_finalize_listener(
            self.clip_archive_sync_worker.on_stream_finalized
        )
        self.eventsub_service.collector.add_online_listener(
            self.telegram_service.on_stream_started
        )

        # ID собственных исходящих сообщений. Ловим эхо своих сообщений через EventSub,
        # чтобы не обрабатывать их как команды (в twitchio 3.x встроенный фильтр по
        # bot_id не подходит — нам нужны команды от собственного аккаунта).
        self._bot_message_ids: set[str] = set()

    def track_sent_message(self, message_id: str | None) -> None:
        if not message_id:
            return
        self._bot_message_ids.add(message_id)
        if len(self._bot_message_ids) > 5000:
            self._bot_message_ids.clear()

    async def start(self, token=None, **options):
        # TwitchIO.run enters start on its own loop and calls close before returning.
        async with twitch_http.pool(), igdb_pool(requests_per_second=1):
            await super().start(token=token, **options)

    async def event_token_refreshed(self, payload):
        await save_twitchio_refresh(payload.user_id, payload.token, payload.refresh_token)

    async def event_ready(self):
        marker = os.getenv("BOT_READY_FILE")
        if marker:
            Path(marker).unlink(missing_ok=True)
        if not self.commands_loaded:
            load_commands(self)
            self.commands_loaded = True

            async with AsyncSessionLocal() as session:
                await ensure_bot_commands(session)

        try:
            await self.add_token(settings.TWITCH_ACCESS_TOKEN, settings.TWITCH_REFRESH_TOKEN)
        except Exception as exc:
            print(f"[Auth] add_token failed: {type(exc).__name__}")
            if marker:
                return

        if not self.eventsub_service.connected:
            try:
                await self.eventsub_service.setup()
            except Exception as exc:
                print(f"[EventSub] setup failed: {exc}")

        if marker and not any(
            ok and name.startswith("channel.chat.message.")
            for name, ok in self.eventsub_service.subscriptions.items()
        ):
            print("[EventSub] No active chat subscription, workers not started")
            return

        try:
            await self.telegram_service.start()
        except Exception as exc:
            print(f"[Telegram] start failed: {exc}")

        try:
            await self.stats_aggregation_worker.start()
        except Exception as exc:
            print(f"[StatsWorker] start failed: {exc}")

        try:
            await self.recording_archive_sync_worker.start()
        except Exception as exc:
            print(f"[VODArchiveSync] start failed: {exc}")

        try:
            await self.clip_archive_sync_worker.start()
        except Exception as exc:
            print(f"[ClipArchiveSync] start failed: {exc}")

        try:
            await self.chat_log_service.start()
        except Exception as exc:
            print(f"[ChatLog] start failed: {exc}")

        try:
            await self.chatter_presence_sync_worker.start()
        except Exception as exc:
            print(f"[Chatters] start failed: {exc}")

        try:
            await self.vip_steal_worker.start()
        except Exception as exc:
            print(f"[VIP] start failed: {exc}")

        try:
            await self.seventv_worker.start()
        except Exception as exc:
            print(f"[7TV] start failed: {exc}")

        print(f"Bot connected as {self.bot_id} to {settings.TWITCH_CHANNELS or [settings.TWITCH_PRIMARY_CHANNEL]}")
        print(f"Commands loaded: {list(self.commands.keys())}")
        print(f"[EventSub] subscriptions: {self.eventsub_service.subscriptions}")
        if marker:
            Path(marker).touch()

    async def close(self, **options):
        """Stop application workers before closing TwitchIO's HTTP clients."""
        if marker := os.getenv("BOT_READY_FILE"):
            Path(marker).unlink(missing_ok=True)
        workers = (
            self.eventsub_service.collector,
            self.recommendation_sheets_sync_scheduler,
            self.stats_aggregation_worker,
            self.recording_archive_sync_worker,
            self.clip_archive_sync_worker,
            self.chat_log_service,
            self.chatter_presence_sync_worker,
            self.vip_steal_worker,
            self.seventv_worker,
            self.telegram_service,
        )
        for worker in workers:
            try:
                await worker.stop()
            except Exception as exc:
                print(f"[Shutdown] {type(worker).__name__}.stop failed: {exc}")
        await super().close(**options)

    def get_context(self, payload, *, cls=None):
        return super().get_context(payload, cls=cls or SafeContext)

    async def event_message(self, payload):
        if payload.source_broadcaster is not None:
            return

        # Пропускаем только эхо собственных отправленных сообщений; командам от
        # собственного аккаунта (chatter.id == bot_id) разрешено работать.
        if payload.id in self._bot_message_ids:
            return

        if payload.text.startswith(self._get_prefix):
            print(f"[CMD] {payload.chatter.name}: {payload.text}")

        if not runtime.BOT_ENABLED:
            if not payload.text.casefold().startswith(f"{self._get_prefix}старт".casefold()):
                return

        self.chat_log_service.enqueue_message(
            payload, is_command=payload.text.startswith(self._get_prefix)
        )

        await self.process_commands(payload)

    async def event_command_invoked(self, context):
        # Логируются только успешные вызовы: событие приходит после выполнения
        # команды. Запись идёт через очередь чата, чтобы не задерживать ответ.
        self.chat_log_service.enqueue_command(context)

    async def event_command_error(self, payload):
        context = payload.context
        error = payload.exception

        if isinstance(error, CommandNotFound):
            invoked = context.invoked_with or (context.message.text if context.message else "")
            print(f"\x1b[31m[CMD] Unknown command: {invoked}\x1b[0m")
            return

        await super().event_command_error(payload)

    async def event_channel_update(self, payload):
        await self.eventsub_service.dispatch("channel_update", payload)

    async def event_stream_online(self, payload):
        await self.eventsub_service.dispatch("stream_start", payload)

    async def event_stream_offline(self, payload):
        await self.eventsub_service.dispatch("stream_end", payload)

    async def event_raid(self, payload):
        await self.eventsub_service.dispatch("raid", payload)

    async def event_follow(self, payload):
        await self.eventsub_service.dispatch("follow", payload)

    async def event_shoutout_create(self, payload):
        await self.eventsub_service.dispatch("channel_shoutout_create", payload)
