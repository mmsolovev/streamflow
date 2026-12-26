"""Работа с таблицей `telegram_announcement_vods`: очередь задач «найти VOD».

Задача, а не колонка в анонсе, потому что после краша трансляции и перезапуска
broadcast один и тот же пост получает два разных VOD — по одному на Twitch
`stream_id`. У каждого своя готовность, свои попытки и своя ошибка.

Очередь опрашивается по `check_at`, поэтому ретраи переживают перезапуск
процесса: состояние лежит в БД, а не в памяти.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import StreamRecording, TelegramAnnouncementVod
from telegram import edit_queue


# Интервал между попытками при инфраструктурной ошибке. Растёт, чтобы не
# долбить Twitch API, когда он лежит.
RETRY_BASE_SECONDS = 120
RETRY_MAX_SECONDS = 1800

# Анонсы, у которых уже есть завершённые VOD-строки, — кандидаты на
# переиспользование поста после краша трансляции.
REBIND_LOOKBACK_HOURS = 12


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_naive_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def next_retry_at(attempts: int) -> datetime:
    """Время следующей попытки с растущей паузой."""
    delay = min(RETRY_BASE_SECONDS * (2 ** max(attempts - 1, 0)), RETRY_MAX_SECONDS)
    return _now() + timedelta(seconds=delay)


async def create_job(
    session: AsyncSession,
    *,
    announcement_id: int | None,
    stream_id: str,
    stream_started_at: datetime | None,
    stream_ended_at: datetime | None,
    check_delay_seconds: int,
    stream_db_id: int | None = None,
) -> int | None:
    """Ставит задачу в очередь. Повторный вызов для того же стрима — no-op.

    Возвращает id созданной задачи либо None, если задача уже была.
    Идемпотентность обеспечивает UNIQUE(stream_id): при повторном
    `stream.offline` или реконнекте задача не задваивается.

    Задача создаётся и без анонса: запись VOD нужна сайту независимо от
    Telegram. `check_at` ставится всегда, иначе такая задача никогда не
    попала бы в обработку.
    """
    started = to_naive_utc(stream_started_at) or _now()
    now = _now()
    # VOD появляется не мгновенно, поэтому первая проверка отложена.
    check_at = now + timedelta(seconds=max(check_delay_seconds, 0))

    existing_result = await session.execute(
        select(TelegramAnnouncementVod).where(
            TelegramAnnouncementVod.stream_id == str(stream_id)
        ).with_for_update()
    )
    existing = existing_result.scalars().first()
    if existing is not None:
        if edit_queue.busy(existing) or getattr(existing, "selected_by_admin", False):
            return None
        # Дозаполняем то, чего не было при первом создании: строку streams
        # мог создать runtime уже после постановки задачи, а анонс — найтись
        # позже. Уже выбранный админом пост не перезаписываем.
        if stream_db_id is not None and existing.stream_db_id is None:
            existing.stream_db_id = int(stream_db_id)
        if announcement_id is not None and existing.announcement_id is None:
            existing.announcement_id = int(announcement_id)
            if existing.status == "pending_selection":
                existing.status = "waiting"
            if existing.check_at is None:
                existing.check_at = check_at
        elif existing.check_at is None and existing.status == "waiting":
            existing.check_at = check_at
        existing.updated_at = now
        return None

    statement = (
        pg_insert(TelegramAnnouncementVod)
        .values(
            announcement_id=announcement_id,
            stream_id=str(stream_id),
            stream_db_id=stream_db_id,
            stream_started_at=started,
            stream_ended_at=to_naive_utc(stream_ended_at),
            status="waiting",
            attempts=0,
            check_at=check_at,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(constraint="uq_telegram_announcement_vods_stream_id")
        .returning(TelegramAnnouncementVod.id)
    )

    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def defer_recent_jobs(
    session: AsyncSession,
    *,
    stream_id: str,
    started_at: datetime,
    window_seconds: int,
) -> int:
    """Убирает из очереди ожидающие задачи сегментов, завершившихся перед рестартом.

    `check_at=NULL` оставляет задачу в состоянии waiting, но исключает её из
    поллера до следующего окончательного завершения эфира.
    """
    started = to_naive_utc(started_at)
    if started is None:
        return 0
    lower = started - timedelta(seconds=max(window_seconds, 0))
    result = await session.execute(
        select(TelegramAnnouncementVod)
        .where(
            TelegramAnnouncementVod.status == "waiting",
            TelegramAnnouncementVod.claim_id.is_(None),
            TelegramAnnouncementVod.selected_by_admin.is_not(True),
            ~edit_queue.pending(),
            TelegramAnnouncementVod.check_at.is_not(None),
            TelegramAnnouncementVod.stream_id != str(stream_id),
            TelegramAnnouncementVod.stream_ended_at >= lower,
            TelegramAnnouncementVod.stream_ended_at <= started,
        )
        .with_for_update(skip_locked=True)
    )
    jobs = list(result.scalars().all())
    now = _now()
    for job in jobs:
        job.check_at = None
        job.updated_at = now
    return len(jobs)


async def schedule_deferred_jobs(
    session: AsyncSession,
    *,
    announcement_id: int,
    check_delay_seconds: int,
) -> int:
    """Возвращает отложенные сегменты этого анонса в очередь после финального offline."""
    result = await session.execute(
        select(TelegramAnnouncementVod)
        .where(
            TelegramAnnouncementVod.announcement_id == announcement_id,
            TelegramAnnouncementVod.status == "waiting",
            TelegramAnnouncementVod.claim_id.is_(None),
            TelegramAnnouncementVod.selected_by_admin.is_not(True),
            ~edit_queue.pending(),
            TelegramAnnouncementVod.check_at.is_(None),
        )
        .with_for_update(skip_locked=True)
    )
    jobs = list(result.scalars().all())
    now = _now()
    check_at = now + timedelta(seconds=max(check_delay_seconds, 0))
    for job in jobs:
        job.check_at = check_at
        job.updated_at = now
    return len(jobs)


async def claim_due(
    session: AsyncSession,
    *,
    now: datetime | None = None,
    limit: int = 10,
) -> list[TelegramAnnouncementVod]:
    """Кандидаты на этот проход. Перед работой reserve повторно проверяет и закрепляет задачу."""
    moment = now or _now()

    result = await session.execute(
        select(TelegramAnnouncementVod)
        .where(
            *edit_queue.eligible(manual=False),
            TelegramAnnouncementVod.status.in_(("waiting", "pending_selection")),
            TelegramAnnouncementVod.check_at.is_not(None),
            TelegramAnnouncementVod.check_at <= moment,
        )
        .order_by(TelegramAnnouncementVod.check_at.asc())
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    return list(result.scalars().all())


async def get_by_id(
    session: AsyncSession,
    job_id: int,
) -> TelegramAnnouncementVod | None:
    result = await session.execute(
        select(TelegramAnnouncementVod).where(TelegramAnnouncementVod.id == job_id)
    )
    return result.scalar_one_or_none()


async def jobs_for_announcement(
    session: AsyncSession,
    announcement_id: int,
) -> list[TelegramAnnouncementVod]:
    """Все задачи анонса, в порядке начала стримов.

    Порядок важен: по нему собирается текст подписи, чтобы ссылки шли
    хронологически, а не в случайном порядке выборки.
    """
    result = await session.execute(
        select(TelegramAnnouncementVod)
        .where(TelegramAnnouncementVod.announcement_id == announcement_id)
        .order_by(TelegramAnnouncementVod.stream_started_at.asc())
    )
    return list(result.scalars().all())


async def resolved_urls(session: AsyncSession, announcement_id: int) -> list[str]:
    """Ссылки на найденные VOD, хронологически.

    Основной путь — `recording_id`. Для старых задач, где связь ещё не
    проставлена, берём все доступные записи стрима (`stream_db_id`): у
    одного стрима их может быть несколько после реконнектов.
    """
    result = await session.execute(
        select(TelegramAnnouncementVod, StreamRecording)
        .outerjoin(
            StreamRecording,
            or_(
                StreamRecording.id == TelegramAnnouncementVod.recording_id,
                and_(
                    StreamRecording.twitch_stream_id == TelegramAnnouncementVod.stream_id,
                    StreamRecording.source == "twitch",
                    StreamRecording.is_available.is_(True),
                ),
                and_(
                    TelegramAnnouncementVod.recording_id.is_(None),
                    StreamRecording.stream_id == TelegramAnnouncementVod.stream_db_id,
                    StreamRecording.source == "twitch",
                    StreamRecording.is_available.is_(True),
                ),
            ),
        )
        .where(
            TelegramAnnouncementVod.announcement_id == announcement_id,
            TelegramAnnouncementVod.status != "no_vod",
        )
        .order_by(
            TelegramAnnouncementVod.stream_started_at.asc(),
            StreamRecording.id.asc(),
        )
    )

    seen: set[str] = set()
    urls: list[str] = []
    for _job, recording in result.all():
        url = recording.url if recording is not None else None
        if url and url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


async def _request(session, job_id, kind, user_id):
    job = await session.scalar(select(TelegramAnnouncementVod).where(
        TelegramAnnouncementVod.id == job_id,
    ).with_for_update().execution_options(populate_existing=True))
    if not job or edit_queue.busy(job):
        return False
    if not await edit_queue.post_available(session, job.announcement_id, job.id):
        return False
    job.updated_at = _now()
    setattr(job, edit_queue.REQUESTS[kind], job.updated_at)
    job.requested_by_user_id = user_id
    job.last_error = None
    return True


async def request_publish(session: AsyncSession, job_id: int, user_id=None) -> bool:
    return await _request(session, job_id, "publish", user_id)


async def request_undo(session: AsyncSession, job_id: int, user_id=None) -> bool:
    return await _request(session, job_id, "undo", user_id)


async def request_restore(session: AsyncSession, job_id: int, user_id=None) -> bool:
    return await _request(session, job_id, "restore", user_id)


async def get_by_stream_id(
    session: AsyncSession,
    stream_id: str,
) -> TelegramAnnouncementVod | None:
    result = await session.execute(
        select(TelegramAnnouncementVod).where(
            TelegramAnnouncementVod.stream_id == str(stream_id)
        ).with_for_update().execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


async def mark_resolved(
    session: AsyncSession,
    *,
    job_id: int,
    recording_id: int | None = None,
    stream_db_id: int | None = None,
) -> None:
    values: dict = {
        "status": "resolved",
        "last_error": None,
        "updated_at": _now(),
    }
    if recording_id is not None:
        values["recording_id"] = int(recording_id)
    if stream_db_id is not None:
        values["stream_db_id"] = int(stream_db_id)
    await session.execute(
        update(TelegramAnnouncementVod)
        .where(TelegramAnnouncementVod.id == job_id)
        .values(**values)
    )


async def mark_no_vod(
    session: AsyncSession,
    *,
    job_id: int,
    reason: str,
    attempts: int,
    max_attempts: int,
) -> bool:
    """Запланировать повторный поиск пока VOD появляется в архиве.

    Возвращает True после исчерпания попыток. До этого задача остаётся в
    очереди с тем же backoff, что и при временной инфраструктурной ошибке.
    """
    exhausted = attempts >= max_attempts
    await session.execute(
        update(TelegramAnnouncementVod)
        .where(TelegramAnnouncementVod.id == job_id)
        .values(
            status="no_vod" if exhausted else "waiting",
            attempts=attempts,
            last_error=reason,
            check_at=None if exhausted else next_retry_at(attempts),
            updated_at=_now(),
        )
    )
    return exhausted


async def mark_failed(
    session: AsyncSession,
    *,
    job_id: int,
    error: str,
    attempts: int,
    max_attempts: int,
) -> bool:
    """Инфраструктурная ошибка. Возвращает True, если попытки исчерпаны.

    Исчерпание попыток переводит задачу в `failed`, а не в `no_vod`: это
    разные диагностические состояния — «Twitch не отдал» и «сломались» .
    """
    if attempts >= max_attempts:
        await session.execute(
            update(TelegramAnnouncementVod)
            .where(TelegramAnnouncementVod.id == job_id)
            .values(
                status="failed",
                attempts=attempts,
                last_error=error,
                updated_at=_now(),
            )
        )
        return True

    await session.execute(
        update(TelegramAnnouncementVod)
        .where(TelegramAnnouncementVod.id == job_id)
        .values(
            attempts=attempts,
            last_error=error,
            check_at=next_retry_at(attempts),
            updated_at=_now(),
        )
    )
    return False


async def recent_finished_streams(
    session: AsyncSession,
    *,
    since: datetime,
) -> list[tuple[int, datetime | None]]:
    """id анонса и `stream_ended_at` его последнего завершённого стрима.

    Основа правила переиспользования: после краша нового анонса нет, и VOD
    нового стрима дописывается в тот же пост.
    """
    result = await session.execute(
        select(
            TelegramAnnouncementVod.announcement_id,
            TelegramAnnouncementVod.stream_ended_at,
        )
        .where(
            or_(
                TelegramAnnouncementVod.status.in_(("resolved", "edited")),
                and_(
                    TelegramAnnouncementVod.status == "waiting",
                    TelegramAnnouncementVod.check_at.is_(None),
                ),
            ),
            TelegramAnnouncementVod.announcement_id.is_not(None),
            TelegramAnnouncementVod.stream_ended_at.is_not(None),
            TelegramAnnouncementVod.stream_ended_at >= since,
        )
        .order_by(TelegramAnnouncementVod.stream_ended_at.desc())
    )
    return [(row[0], row[1]) for row in result.all()]


__all__ = [
    "REBIND_LOOKBACK_HOURS",
    "RETRY_BASE_SECONDS",
    "RETRY_MAX_SECONDS",
    "claim_due",
    "create_job",
    "defer_recent_jobs",
    "get_by_id",
    "get_by_stream_id",
    "jobs_for_announcement",
    "mark_failed",
    "mark_no_vod",
    "mark_resolved",
    "next_retry_at",
    "recent_finished_streams",
    "request_publish",
    "request_restore",
    "request_undo",
    "resolved_urls",
    "schedule_deferred_jobs",
    "to_naive_utc",
]
