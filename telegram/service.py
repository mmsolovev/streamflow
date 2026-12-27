"""Жизненный цикл Telegram-интеграции: polling, VOD-поллер, правка анонсов.

Запускается вместе с Twitch-ботом и живёт в его же asyncio loop. Отдельный
процесс не нужен: состояние в PostgreSQL, логи общие.

Порядок работы при завершении стрима такой:
  1. `on_stream_ended` — нашли пост-анонс и поставили задачу с отложенной
     проверкой VOD (по умолчанию +11 минут: Twitch отдаёт запись не сразу);
  2. VOD-поллер раз в минуту забирает готовые задачи;
  3. нашёлся VOD — пересобираем текст подписи целиком и правим пост;
     не нашлось — WARNING в лог, пост остаётся нетронутым.

Правило переиспользования анонса (краш трансляции) живёт здесь же, в
`on_stream_ended`: если свежего анонса нет, VOD нового broadcast дописывается
в тот же пост, где уже стояла ссылка на предыдущую трансляцию.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any

import aiohttp
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import LinkPreviewOptions, MessageEntity
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

import config.settings as settings

from utils.time_utils import utc_now_naive
from database.db import AsyncSessionLocal
from database.models import (
    TelegramAnnouncement,
    TelegramAnnouncementVod,
    TelegramPostEditOperation,
)
from services import recording_service
from telegram import announcements, edit_queue, post_edit, post_edit_store, vod_jobs
from telegram.handlers import router as channel_router
from telegram.matcher import (
    build_channel_link_matcher,
    in_rebind_window,
    normalize_dt,
    pick_candidate,
)
from telegram.vod_service import VodLookupError, fetch_vods_for_stream
from utils.logger import get_logger


logger = get_logger("telegram.service")

COMMAND_POLL_INTERVAL_SECONDS = 5


class TelegramService:
    """Единая точка входа: старт, останов, реакция на конец стрима."""

    def __init__(
        self,
        *,
        enabled: bool | None = None,
        token: str | None = None,
        channel_id: str | int | None = None,
    ) -> None:
        self.enabled = settings.TELEGRAM_ENABLED if enabled is None else enabled
        self.token = settings.TELEGRAM_BOT_TOKEN if token is None else token
        self.channel_id = settings.TELEGRAM_CHANNEL_ID if channel_id is None else channel_id

        self.poll_interval_seconds = settings.TELEGRAM_VOD_POLL_INTERVAL_SECONDS
        self.max_attempts = settings.TELEGRAM_VOD_MAX_ATTEMPTS
        # Фиксированное окно исключает рекламу во время долгого эфира.
        self.before_hours = 1
        self.after_minutes = 60
        self.rebind_window_minutes = settings.TELEGRAM_REBIND_WINDOW_MINUTES

        # Логин канала стримера выводится из TWITCH_PRIMARY_CHANNEL, а
        # TELEGRAM_CHANNEL_ID — это id чата для Bot API. Разные вещи.
        self.matcher = build_channel_link_matcher(
            settings.TELEGRAM_CHANNEL_URL,
            settings.TELEGRAM_LINK_DOMAINS,
        )
        self.channel_login = settings.TWITCH_PRIMARY_CHANNEL

        self.bot: Bot | None = None
        self.dispatcher: Dispatcher | None = None
        self._polling_task: asyncio.Task | None = None
        self._poller_task: asyncio.Task | None = None
        self._command_task: asyncio.Task | None = None
        self._http: aiohttp.ClientSession | None = None

    # ------------------------------------------------------------------
    # Жизненный цикл
    # ------------------------------------------------------------------

    async def start(self) -> None:
        """Поднимает polling канала и VOD-поллер. Не бросает исключений.

        Ошибка Telegram не должна ронять Twitch-бота: интеграция вспомогательная,
        и потерять праку анонса лучше, чем упасть целиком.
        """
        if not self.enabled:
            logger.info("Telegram integration disabled (TELEGRAM_ENABLED=false)")
            return

        if not self.token:
            logger.error("TELEGRAM_ENABLED=true but TELEGRAM_BOT_TOKEN is empty")
            return

        if not self.channel_id:
            logger.error("TELEGRAM_ENABLED=true but TELEGRAM_CHANNEL_ID is empty")
            return

        try:
            # parse_mode здесь НЕ задаётся намеренно: подпись уходит
            # обычным текстом с entities, и Telegram запрещает смешивать
            # entities с parse_mode. Ссылка и кастомный эмодзи задаются
            # сущностями, а не тегами.
            bot = Bot(token=self.token)
            self.bot = bot
            await bot.get_me()

            dispatcher = Dispatcher()
            dispatcher.include_router(channel_router)
            self.dispatcher = dispatcher

            # handle_signals=False обязателен: бот запускается не как
            # самостоятельное приложение, его SIGINT/SIGTERM обслуживает
            # основной процесс, иначе aiogram перехватит сигнал и положит
            # весь процесс вместе с EventSub.
            self._polling_task = asyncio.create_task(
                self._polling_loop(),
                name="telegram-polling",
            )
            self._poller_task = asyncio.create_task(
                self._vod_poller_loop(),
                name="telegram-vod-poller",
            )
            self._http = aiohttp.ClientSession()
            self._command_task = asyncio.create_task(
                self._command_loop(),
                name="telegram-post-edit-commands",
            )

            logger.info(
                "Telegram integration started for chat %s, primary channel %s",
                self.channel_id,
                self.channel_login,
            )
        except Exception:
            logger.exception("Failed to start Telegram integration")
            await self.stop()

    async def stop(self) -> None:
        for task in (self._polling_task, self._poller_task, self._command_task):
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        self._polling_task = None
        self._poller_task = None
        self._command_task = None

        if self._http and not self._http.closed:
            await self._http.close()
        self._http = None

        if self.bot:
            session = self.bot.session
            if session is not None:
                try:
                    await session.close()
                except Exception:
                    logger.debug("Failed to close Telegram bot session", exc_info=True)
        self.bot = None
        self.dispatcher = None

    async def _polling_loop(self) -> None:
        """Long polling апдейтов канала в общем loop с Twitch-ботом."""
        dispatcher, bot = self.dispatcher, self.bot
        if dispatcher is None or bot is None:
            return

        try:
            await dispatcher.start_polling(
                bot,
                handle_signals=False,
                allowed_updates=["channel_post", "edited_channel_post"],
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Telegram polling stopped with error")

    async def _vod_poller_loop(self) -> None:
        await self._poll(self.poll_interval_seconds, self.process_due_jobs)

    async def _command_loop(self) -> None:
        await self._poll(COMMAND_POLL_INTERVAL_SECONDS, self._process_commands)

    async def _poll(self, interval, process):
        while True:
            await asyncio.sleep(interval)
            try:
                await process()
            except Exception:
                logger.exception("Telegram queue poll failed; retrying next cycle")

    async def _process_commands(self) -> None:
        async with AsyncSessionLocal() as session:
            await edit_queue.recover(session)
            ids = list(await session.scalars(
                select(TelegramAnnouncementVod.id)
                .where(*edit_queue.eligible(manual=True))
                .order_by(TelegramAnnouncementVod.updated_at, TelegramAnnouncementVod.id)
                .limit(20)
            ))
        await self._run_batch(ids, manual=True)

    async def _run_batch(self, ids, *, manual):
        for job_id in ids:
            try:
                await self._process_job(job_id, manual=manual, scheduled=not manual)
            except Exception:
                logger.exception("Telegram task %s failed", job_id)

    async def _reverse(self, session, job, kind):
        post = await announcements.get_by_id(session, job.announcement_id, lock=True)
        if post is None:
            job.last_error = "Announcement not found"
            return
        if post.manually_edited or post.status == "skipped":
            job.last_error = "Пост изменён вручную, действие заблокировано"
            return
        if edit_queue.post_changed(job, post):
            job.last_error = "Пост изменился после запроса. Сверьте его перед повтором."
            return

        if kind == "undo":
            previous = await session.scalar(
                select(TelegramPostEditOperation)
                .where(
                    TelegramPostEditOperation.announcement_id == post.id,
                    TelegramPostEditOperation.kind == "publish",
                    TelegramPostEditOperation.status == "applied",
                )
                .order_by(TelegramPostEditOperation.id.desc()).limit(1)
            )
            if previous is None:
                job.last_error = "Нет применённой операции для отмены"
                return
            if previous.job_id != job.id or post.edited_text != previous.after_text:
                job.last_error = "Пост изменён после правки бота, отмена заблокирована"
                return
            text, entities = previous.before_text, announcements.load_entities(previous.before_entities)
        else:
            text, entities = announcements.original_of(post)
            if text is None and not entities:
                job.last_error = "Оригинал поста не сохранён"
                return
        await self._send_edit(session, job, post, kind, text or "", entities)

    async def _set_job_error(self, job_id, error, *, session):
        await session.execute(
            update(TelegramAnnouncementVod)
            .where(TelegramAnnouncementVod.id == job_id)
            .values(last_error=error, updated_at=utc_now_naive())
        )

    async def on_stream_ended(self, stream_session: dict[str, Any]) -> None:
        """`stream.offline`: ищем анонс и ставим задачу на VOD.

        Принимает runtime-сессию целиком, потому что нужны `stream_id` и
        границы трансляции. Ошибки не пробрасываются: вызывается из
        финализации runtime-сессии, и падение здесь сорвало бы запись
        статистики стрима.
        """
        if not self.enabled:
            return

        # В колонке stream_id текст: формат Twitch исторически строковый,
        # и int-гипотеза рано или поздно ломается на больших значениях.
        raw_stream_id = stream_session.get("stream_id")
        stream_id = str(raw_stream_id) if raw_stream_id is not None else ""
        started_at = normalize_dt(stream_session.get("started_at"))
        ended_at = normalize_dt(stream_session.get("ended_at"))
        if not stream_id or started_at is None:
            logger.debug("Stream session without stream_id/started_at, nothing to announce")
            return

        try:
            async with AsyncSessionLocal() as session:
                announcement_id = await self._bind_announcement(
                    session,
                    stream_id=stream_id,
                    started_at=started_at,
                )
                settings_row = await post_edit_store.get_settings(session)
                delay_seconds = settings_row.delay_seconds
                job_id = await vod_jobs.create_job(
                    session,
                    announcement_id=announcement_id,
                    stream_id=stream_id,
                    stream_db_id=stream_session.get("stream_db_id"),
                    stream_started_at=started_at,
                    stream_ended_at=ended_at or started_at,
                    check_delay_seconds=delay_seconds,
                )
                if announcement_id is not None:
                    await vod_jobs.schedule_deferred_jobs(
                        session,
                        announcement_id=announcement_id,
                        check_delay_seconds=delay_seconds,
                    )
                await session.commit()

            if job_id is None:
                logger.info(
                    "VOD job for stream %s already exists, keeping the existing one",
                    stream_id,
                )
                return

            if announcement_id is None:
                logger.info(
                    "No Telegram announcement found for stream %s; waiting for admin selection",
                    stream_id,
                )
                return

            logger.info(
                "Announcement %s bound to stream %s, VOD check in %ss",
                announcement_id,
                stream_id,
                delay_seconds,
            )
        except Exception:
            logger.exception("Failed to schedule Telegram VOD check for stream %s", stream_id)

    async def on_stream_started(self, stream_session: dict[str, Any]) -> None:
        """Усыпляет ожидающие VOD-проверки, если broadcast быстро возобновился.

        Offline сам по себе ещё не означает конец эфира. Пока длится окно
        ожидания, проверка не должна ни обращаться к Twitch, ни править пост.
        Отложенные задачи будут разбужены при следующем окончательном offline.
        """
        if not self.enabled:
            return

        started_at = normalize_dt(stream_session.get("started_at"))
        stream_id = stream_session.get("stream_id")
        if started_at is None or stream_id is None:
            return

        try:
            async with AsyncSessionLocal() as session:
                settings_row = await post_edit_store.get_settings(session)
                await vod_jobs.defer_recent_jobs(
                    session,
                    stream_id=str(stream_id),
                    started_at=started_at,
                    window_seconds=settings_row.delay_seconds,
                )
                await session.commit()
        except Exception:
            logger.exception("Failed to defer Telegram VOD jobs for stream %s", stream_id)

    async def _bind_announcement(
        self,
        session,
        *,
        stream_id: str,
        started_at: datetime,
    ) -> int | None:
        """Выбирает ближайший свежий пост, иначе переиспользование.

        Возвращает id анонса либо None.
        """
        window_start = started_at - timedelta(hours=self.before_hours)
        window_end = started_at + timedelta(minutes=self.after_minutes)

        posts = await announcements.recent_posts(
            session,
            chat_id=self.chat_id,
            posted_after=window_start,
            posted_before=window_end,
        )
        bound_ids = await announcements.recent_bound_ids(
            session,
            chat_id=self.chat_id,
            posted_after=window_start,
        )

        candidates = [
            {
                "id": post.id,
                "message_id": post.message_id,
                "posted_at": post.posted_at,
                "text_snapshot": post.text_snapshot,
                "caption_snapshot": post.caption_snapshot,
                "is_forward": post.is_forward,
                # Ссылка на канал может быть скрытой подписью, и в тексте
                # поста её нет: без разобранных адресов отбор отсёк бы анонс.
                "link_urls": announcements.load_link_urls(post.link_urls),
            }
            for post in posts
            # Уже привязанные посты исключаем, но помеченные стримером как
            # skipped — тоже: их править нельзя по требованию.
            if post.status != "skipped"
        ]

        chosen = pick_candidate(
            candidates,
            matcher=self.matcher,
            started_at=started_at,
            before_hours=self.before_hours,
            after_minutes=self.after_minutes,
            exclude_message_ids=bound_ids,
        )
        if chosen:
            return chosen["id"]

        return await self._find_rebind_candidate(
            session,
            stream_id=stream_id,
            started_at=started_at,
        )

    async def _find_rebind_candidate(
        self,
        session,
        *,
        stream_id: str,
        started_at: datetime,
    ) -> int | None:
        """Тот же пост для нового broadcast после краша трансляции.

        Стример не публикует новый анонс, поэтому VOD новой трансляции
        дописывается в пост, где уже стоит ссылка на предыдущую — если
        предыдущая закончилась недавно.
        """
        rebind_since = started_at - timedelta(minutes=self.rebind_window_minutes)

        finished = await vod_jobs.recent_finished_streams(session, since=rebind_since)
        for announcement_id, previous_ended_at in finished:
            if not in_rebind_window(previous_ended_at, started_at, self.rebind_window_minutes):
                continue

            existing_jobs = await vod_jobs.jobs_for_announcement(session, announcement_id)
            if any(str(job.stream_id) == str(stream_id) for job in existing_jobs):
                continue

            logger.info(
                "Reusing announcement %s for stream %s after stream restart",
                announcement_id,
                stream_id,
            )
            return announcement_id

        return None

    # ------------------------------------------------------------------
    # Обработка очереди VOD
    # ------------------------------------------------------------------

    async def process_due_jobs(self) -> None:
        """Один проход по очереди. Дёргается поллером и ручным скриптом."""
        if not self.enabled:
            return

        async with AsyncSessionLocal() as session:
            candidates = await vod_jobs.claim_due(session)
            ids = [job.id for job in candidates]
        await self._run_batch(ids, manual=False)

    async def _process_job(self, job_id: int, *, manual=False, scheduled=False) -> None:
        async with AsyncSessionLocal() as session:
            claim = await edit_queue.reserve(session, job_id, manual=manual, scheduled=scheduled)
            if claim is None:
                return
            job, command = claim
            token = job.claim_id
            try:
                await edit_queue.verify(session, job)
                if self.bot is None or self._http is None:
                    await edit_queue.abandon(session, job)
                elif command in ("restore", "undo"):
                    await self._reverse(session, job, command)
                else:
                    await self._process_job_in_session(session, job, manual=manual)
                if job.claim_id is not None:
                    edit_queue.release(job)
                await session.commit()
            except edit_queue.LostClaim:
                await edit_queue.abort(session, job_id, token)
            except (Exception, asyncio.CancelledError):
                await edit_queue.abort(session, job_id, token)
                raise

    async def _lookup(self, session, job):
        await session.commit()
        try:
            return await fetch_vods_for_stream(
                session=self._http,
                channel_login=self.channel_login,
                stream_id=job.stream_id,
                client_id=settings.CLIENT_ID,
            )
        finally:
            await edit_queue.verify(session, job)

    async def _process_job_in_session(self, session, job, *, manual=False) -> None:
        """Одна задача: поиск VOD, затем правка анонса."""
        attempts = (job.attempts or 0) + 1

        settings_row = await post_edit_store.get_settings(session)
        if not manual and not settings_row.enabled:
            logger.info("Post-stream editing is disabled, leaving job %s waiting", job.id)
            return

        if self._http is None or self.bot is None:
            logger.warning("Telegram service is not started, skipping job %s", job.id)
            return

        recording = (
            await recording_service.get_by_id(session, job.recording_id)
            if job.recording_id
            else None
        )
        if recording is None:
            try:
                vods = await self._lookup(session, job)
            except edit_queue.LostClaim:
                raise
            except VodLookupError as exc:
                if manual:
                    job.last_error = str(exc)
                    return
                exhausted = await vod_jobs.mark_failed(
                    session,
                    job_id=job.id,
                    error=str(exc),
                    attempts=attempts,
                    max_attempts=self.max_attempts,
                )
                logger.warning(
                    "VOD check for stream %s failed (attempt %s/%s)%s: %s",
                    job.stream_id,
                    attempts,
                    self.max_attempts,
                    " and gave up" if exhausted else "",
                    exc,
                )
                return
            except Exception as unexpected:
                if manual:
                    job.last_error = f"{type(unexpected).__name__}: {unexpected}"
                    return
                exhausted = await vod_jobs.mark_failed(
                    session,
                    job_id=job.id,
                    error=f"{type(unexpected).__name__}: {unexpected}",
                    attempts=attempts,
                    max_attempts=self.max_attempts,
                )
                logger.exception(
                    "Unexpected error checking VOD for stream %s (attempt %s/%s)",
                    job.stream_id,
                    attempts,
                    self.max_attempts,
                )
                if exhausted:
                    logger.warning("Giving up on stream %s", job.stream_id)
                return

            vods = [vod for vod in vods if vod.get("url")]
            if not vods:
                if manual:
                    job.last_error = "VOD not found in channel archive"
                    return
                exhausted = await vod_jobs.mark_no_vod(
                    session,
                    job_id=job.id,
                    reason="VOD not found in channel archive",
                    attempts=attempts,
                    max_attempts=self.max_attempts,
                )
                logger.info(
                    "No VOD for stream %s on attempt %s/%s%s",
                    job.stream_id,
                    attempts,
                    self.max_attempts,
                    "; giving up" if exhausted else "; will retry",
                )
                return

            stream_db_id = await self._ensure_stream_for_job(session, job)
            recordings = []
            for vod in vods:
                recording = await recording_service.upsert_from_vod(
                    session,
                    stream_id=stream_db_id,
                    vod=vod,
                )
                if recording is not None:
                    recordings.append(recording)
            if not recordings:
                await vod_jobs.mark_failed(
                    session,
                    job_id=job.id,
                    error="VOD has no URL",
                    attempts=attempts,
                    max_attempts=self.max_attempts,
                )
                return
            recording = recordings[0]
            await vod_jobs.mark_resolved(
                session,
                job_id=job.id,
                recording_id=recordings[0].id,
                stream_db_id=stream_db_id,
            )

        if job.announcement_id is None:
            # Запись сохранена для сайта, но править пост не нужно.
            logger.info(
                "VOD %s stored for stream %s without an announcement",
                recording.url if recording else job.stream_id,
                job.stream_id,
            )
            return

        urls = await vod_jobs.resolved_urls(session, job.announcement_id)
        await self._apply_edit(session, job=job, vod_urls=urls)

    async def _ensure_stream_for_job(self, session, job) -> int:
        """`streams.id` для задачи. Для старых задач строки может не быть."""
        stream_db_id = await recording_service.ensure_stream(
            session,
            stream_db_id=job.stream_db_id,
            twitch_stream_id=job.stream_id,
            started_at=job.stream_started_at,
            ended_at=job.stream_ended_at,
        )
        if job.stream_db_id is None:
            job.stream_db_id = int(stream_db_id)
        return int(stream_db_id)

    async def _apply_edit(self, session, *, job, vod_urls: list[str]) -> None:
        """Пересобирает текст подписи и правит пост."""
        announcement_id = job.announcement_id
        announcement = await announcements.get_by_id(session, announcement_id, lock=True)
        if announcement is None:
            await self._set_job_error(job.id, "Announcement not found", session=session)
            return

        if announcement.status == "skipped" or announcement.manually_edited:
            await self._set_job_error(job.id, "Пост изменён вручную", session=session)
            return
        if edit_queue.post_changed(job, announcement):
            job.status = "edit_failed"
            job.check_at = None
            job.last_error = "Пост изменился после запроса. Сверьте его перед повтором."
            return

        settings_row = await post_edit_store.get_settings(session)
        template = post_edit_store.template_from_settings(settings_row)
        try:
            text, entities = post_edit.render_post(
                template,
                vod_urls,
                media_kind=announcement.media_kind,
            )
        except ValueError as exc:
            await self._set_job_error(job.id, f"Некорректный шаблон: {exc}", session=session)
            return

        if not text:
            await self._set_job_error(job.id, "Шаблон дал пустой текст", session=session)
            return

        await self._send_edit(session, job, announcement, "publish", text, entities)

    async def _send_edit(self, session, job, post, kind, text, entities):
        message_entities = [MessageEntity(**entity) for entity in entities] or None
        before, before_entities = announcements.snapshot_of(post)
        operation = TelegramPostEditOperation(
            job_id=job.id, announcement_id=post.id, kind=kind, status="queued",
            before_text=before, before_entities=announcements.dump_entities(before_entities),
            after_text=text, after_entities=announcements.dump_entities(entities),
            requested_by_user_id=job.requested_by_user_id, created_at=utc_now_naive(),
        )
        session.add(operation)
        previous_status = job.status
        job.status = "applying"
        job.last_error = None
        job.claimed_at = job.updated_at = operation.created_at
        edit_queue.clear_request(job)
        # The journal must be durable before Telegram can see the request.
        await session.commit()

        error = None
        try:
            if post.media_kind:
                await self.bot.edit_message_caption(
                    chat_id=post.chat_id, message_id=post.message_id,
                    caption=text, caption_entities=message_entities,
                )
            else:
                await self.bot.edit_message_text(
                    chat_id=post.chat_id, message_id=post.message_id, text=text,
                    entities=message_entities, link_preview_options=LinkPreviewOptions(is_disabled=True),
                )
        except TelegramBadRequest as exc:
            if "not modified" not in str(exc).casefold():
                error = f"Telegram: {exc}"

        await edit_queue.verify(session, job)
        await session.refresh(post, with_for_update=True)
        if post.manually_edited or post.status == "skipped":
            await edit_queue.abandon(session, job)
            return
        now = utc_now_naive()
        job.updated_at = now
        if error:
            operation.status = "failed"
            operation.error = job.last_error = error
            job.status = "edit_failed" if kind == "publish" else previous_status
            return

        await edit_queue.complete(session, job, post, operation)

    # Служебное
    # ------------------------------------------------------------------

    @property
    def chat_id(self) -> int:
        """Числовой id чата для фильтра по БД.

        Bot API принимает и `@username`, но для колонки chat_id нужен именно
        числовой id: с @username запрос вернёт пусто и кандидат не найдётся.
        """
        raw = str(self.channel_id)
        try:
            return int(raw)
        except ValueError:
            raise ValueError(
                "TELEGRAM_CHANNEL_ID должен быть числовым id вида -100... "
                f"(сейчас {raw!r}). Узнать: python utils/telegram_channel_info.py"
            )


__all__ = ["TelegramService"]
