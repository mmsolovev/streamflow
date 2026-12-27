"""Admin API for the Telegram post-stream editing section."""
from __future__ import annotations

from html import escape

from services import twitch_http
from fastapi import APIRouter, Depends, HTTPException, Query, status

import config.settings as settings

from utils.time_utils import utc_now_naive
from backend.deps import EditorDep, SessionDep
from backend.repositories import telegram_post_edit as repo
from backend.schemas.telegram_post_edit import (
    ActionAcceptedOut,
    AnnouncementOption,
    PostEditRunView,
    PostEditSettingsPatch,
    PostEditSettingsView,
    PostStreamView,
    PostStreamVersion,
    PreviewView,
    RecordingView,
    AnnouncementBindingView,
    OperationView,
    ReviewIn,
    RunActionIn,
    SetTargetIn,
    TemplatePreviewIn,
    VodCheckOut,
)
from database.models import TelegramAnnouncement, TelegramAnnouncementVod
from services import recording_service
from telegram import announcements, edit_queue, post_edit, post_edit_store, vod_jobs
from telegram.entities import extract_link_urls, utf16_to_index
from telegram.templates import media_text_limit
from telegram.vod_service import fetch_vod_for_stream

router = APIRouter(prefix="/admin/telegram/post-stream", tags=["telegram-post-stream"])


def _settings_view(row) -> PostEditSettingsView:
    return PostEditSettingsView(
        enabled=row.enabled,
        delay_seconds=row.delay_seconds,
        header=row.header,
        item=row.item,
        separator=row.separator,
        footer=row.footer,
        link_label=row.link_label,
        updated_at=row.updated_at,
    )


def _recording_view(recording) -> RecordingView:
    return RecordingView(
        id=int(recording.id),
        url=recording.url,
        twitch_video_id=recording.twitch_video_id,
        twitch_stream_id=recording.twitch_stream_id,
        title=recording.title,
        duration_minutes=recording.duration_minutes,
        recorded_at=recording.recorded_at,
        is_available=bool(recording.is_available),
    )


def _run_view(row, recordings: list | None = None) -> PostEditRunView:
    run, stream, recording = row
    all_recordings = list(recordings or [])
    if recording is not None and all(item.id != recording.id for item in all_recordings):
        all_recordings.insert(0, recording)
    primary = recording or (all_recordings[0] if all_recordings else None)
    return PostEditRunView(
        id=run.id,
        stream_id=run.stream_id,
        stream_title=stream.title if stream else None,
        stream_started_at=run.stream_started_at,
        stream_ended_at=run.stream_ended_at,
        announcement_id=run.announcement_id,
        recording_id=primary.id if primary is not None else run.recording_id,
        twitch_video_id=primary.twitch_video_id if primary is not None else None,
        recordings=[_recording_view(item) for item in all_recordings],
        status=edit_queue.display_status(run),
        activity_since=edit_queue.activity_since(run),
        vod_url=primary.url if primary is not None else None,
        last_error=run.last_error,
        selected_by_admin=bool(run.selected_by_admin),
        check_at=run.check_at,
        applied_at=run.applied_at,
        undone_at=run.undone_at,
    )


def _conflict():
    return HTTPException(status_code=409, detail="Пост уже в очереди, правится или требует ручной сверки.")


async def _editable_run(session, run_id):
    row = await repo.get_run(session, run_id, lock=True)
    if row is None:
        raise HTTPException(status_code=404, detail="Стрим не найден.")
    run = row[0]
    if edit_queue.busy(run):
        raise _conflict()
    return run


async def _resolve_run_for_post(
    session,
    *,
    run,
    post,
    delay_seconds: int,
    run_id: int | None = None,
    announcement_id: int | None = None,
):
    """Keep a VOD job and a Telegram post tied to the same broadcast.

    A missing ``stream.offline`` event can leave a stream without a Telegram
    job.  Previously selecting its post only changed ``announcement_id`` on
    the previous job, so the subsequent VOD lookup still used the old
    ``stream_id``.  Recover the missing job from the announcement timestamp;
    never rewrite the old job to a different Twitch broadcast.
    """
    run_started_at = getattr(run, "stream_started_at", None)
    post_posted_at = getattr(post, "posted_at", None)
    target_run_id = run_id if run_id is not None else run.id
    target_announcement_id = (
        announcement_id if announcement_id is not None else post.id
    )
    if run_started_at is None or post_posted_at is None:
        await repo.set_target(
            session,
            run_id=target_run_id,
            announcement_id=target_announcement_id,
            delay_seconds=delay_seconds,
        )
        return run

    distance = abs((run_started_at - post_posted_at).total_seconds())
    if distance <= 3600:
        await repo.set_target(
            session,
            run_id=target_run_id,
            announcement_id=target_announcement_id,
            delay_seconds=delay_seconds,
        )
        return run

    candidate = await repo.nearest_stream_for_announcement(
        session,
        posted_at=post_posted_at,
        exclude_stream_id=run.stream_id,
    )
    if candidate is None or not candidate.external_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Пост не соответствует выбранному стриму. "
                "Для него не найден отдельный стрим в том же временном окне."
            ),
        )

    active_run = await vod_jobs.get_by_stream_id(session, str(candidate.external_id))
    if active_run is None:
        await vod_jobs.create_job(
            session,
            announcement_id=target_announcement_id,
            stream_id=str(candidate.external_id),
            stream_db_id=candidate.id,
            stream_started_at=candidate.started_at,
            stream_ended_at=candidate.ended_at or candidate.started_at,
            check_delay_seconds=delay_seconds,
        )
        active_run = await vod_jobs.get_by_stream_id(session, str(candidate.external_id))

    if active_run is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Не удалось создать задачу проверки VOD для выбранного стрима.",
        )

    if edit_queue.busy(active_run):
        raise _conflict()
    if active_run.announcement_id not in (None, post.id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Для найденного стрима уже выбран другой Telegram-пост.",
        )

    # If the old job was accidentally retargeted, restore its last successfully
    # edited post using the immutable operation history.  This keeps the old
    # broadcast and the new broadcast as two independent jobs.
    if active_run.id != run.id:
        previous_operation = await repo.latest_applied_operation(session, run.id)
        if previous_operation is not None:
            run.announcement_id = previous_operation.announcement_id
            run.status = "edited"
        else:
            run.announcement_id = None
            run.status = "pending_selection"
        run.selected_by_admin = False
        run.check_at = None
        run.last_error = None

    await repo.set_target(
        session,
        run_id=active_run.id,
        announcement_id=target_announcement_id,
        delay_seconds=delay_seconds,
    )
    return active_run


def _binding_views(rows: list[tuple]) -> list[AnnouncementBindingView]:
    grouped: dict[int, tuple] = {}
    recordings: dict[int, list] = {}
    for job, stream, recording in rows:
        grouped.setdefault(int(job.id), (job, stream))
        if recording is not None:
            current = recordings.setdefault(int(job.id), [])
            if all(item.id != recording.id for item in current):
                current.append(recording)
    return [
        AnnouncementBindingView(
            job_id=job.id,
            stream_id=job.stream_id,
            stream_db_id=int(stream.id) if stream is not None else job.stream_db_id,
            stream_title=stream.title if stream else None,
            stream_started_at=job.stream_started_at,
            stream_ended_at=job.stream_ended_at,
            status=edit_queue.display_status(job),
            recordings=[_recording_view(item) for item in recordings.get(job_id, [])],
        )
        for job_id, (job, stream) in grouped.items()
    ]


def _announcement_view(
    post: TelegramAnnouncement,
    *,
    image_url: str | None = None,
    binding_rows: list[tuple] | None = None,
) -> AnnouncementOption:
    original_text = post.original_caption or post.original_text
    current_text = post.edited_text or post.caption_snapshot or post.text_snapshot
    original_value, original_entities = announcements.original_of(post)
    current_value, current_entities = announcements.snapshot_of(post)
    bindings = _binding_views(binding_rows or [])
    return AnnouncementOption(
        id=post.id,
        message_id=post.message_id,
        posted_at=post.posted_at,
        media_kind=post.media_kind,
        status=post.status,
        manually_edited=bool(post.manually_edited),
        preview=repo.announcement_preview(post),
        link_urls=announcements.load_link_urls(post.link_urls),
        original_text=original_text,
        current_text=current_text,
        original_html=_preview_html(original_value or "", original_entities),
        current_html=_preview_html(current_value or current_text or "", current_entities),
        image_url=image_url,
        binding_count=len(bindings),
        bindings=bindings,
    )


def _preview_html(text: str, entities: list[dict]) -> str:
    links = [
        entity for entity in entities
        if entity.get("type") == "text_link" and entity.get("url")
    ]
    if not links:
        return escape(text)

    parts: list[str] = []
    cursor = 0
    for entity in sorted(links, key=lambda item: int(item.get("offset", 0))):
        start = utf16_to_index(text, int(entity.get("offset", 0)))
        end = utf16_to_index(text, int(entity.get("offset", 0)) + int(entity.get("length", 0)))
        if start < cursor or end > len(text) or end <= start:
            continue
        parts.append(escape(text[cursor:start]))
        parts.append(
            f'<a href="{escape(str(entity["url"]), quote=True)}" target="_blank" rel="noreferrer">'
            f"{escape(text[start:end])}</a>"
        )
        cursor = end

    parts.append(escape(text[cursor:]))
    return "".join(parts)


def _preview_view(
    *,
    text: str,
    html: str,
    media_kind: str | None,
    image_url: str | None,
    vod_urls: list[str],
    is_sample: bool,
) -> PreviewView:
    return PreviewView(
        text=text,
        html=html,
        media_kind=media_kind,
        image_url=image_url,
        character_count=len(text),
        character_limit=media_text_limit(media_kind),
        is_sample=is_sample,
        vod_urls=vod_urls,
    )


def _operation_view(operation) -> OperationView:
    return OperationView(
        id=operation.id,
        job_id=operation.job_id,
        announcement_id=operation.announcement_id,
        kind=operation.kind,
        status=operation.status,
        before_text=operation.before_text,
        after_text=operation.after_text,
        before_urls=extract_link_urls(operation.before_text, announcements.load_entities(operation.before_entities)),
        after_urls=extract_link_urls(operation.after_text, announcements.load_entities(operation.after_entities)),
        error=operation.error,
        created_at=operation.created_at,
        applied_at=operation.applied_at,
    )


async def _build_state(
    session,
    *,
    run_id: int | None,
    runs_offset: int = 0,
    runs_limit: int = 30,
    announcements_offset: int = 0,
    announcements_limit: int = 50,
    announcement_search: str | None = None,
) -> PostStreamView:
    # Read first so a concurrent commit during assembly triggers another refresh.
    version = await repo.panel_version(session, run_id)
    settings_row = await repo.get_settings(session)
    runs, runs_total = await repo.list_runs_page(
        session,
        limit=runs_limit,
        offset=runs_offset,
    )
    if run_id is not None:
        target_row = next((row for row in runs if row[0].id == run_id), None)
        if target_row is None:
            target_row = await repo.get_run(session, run_id)
    elif runs_offset:
        target_row = await repo.latest_run(session)
    else:
        target_row = runs[0] if runs else None
    posts, announcements_total = await repo.list_announcements_page(
        session,
        limit=announcements_limit,
        offset=announcements_offset,
        search=announcement_search,
    )
    if target_row is not None and all(row[0].id != target_row[0].id for row in runs):
        runs = [target_row, *runs]

    run_recordings = await repo.job_recordings(session, [row[0] for row in runs])
    target_post = None
    if target_row is not None and target_row[0].announcement_id is not None:
        post_id = target_row[0].announcement_id
        target_post = next((item for item in posts if item.id == post_id), None)
        if target_post is None:
            target_post = await repo.get_announcement(session, post_id)
            if target_post is not None:
                posts.append(target_post)
    post_ids = [int(post.id) for post in posts]
    images = await repo.announcement_images(session, post_ids)
    bindings = await repo.announcement_bindings(session, post_ids)
    template = post_edit_store.template_from_settings(settings_row)
    operations = (
        await repo.list_operations(session, int(target_row[0].id))
        if target_row is not None
        else []
    )

    media_kind = None
    image_url = None
    urls: list[str] = []
    if target_row is not None:
        run, _stream, target_recording = target_row
        if run.announcement_id is not None:
            media_kind = target_post.media_kind if target_post else None
            urls = await repo.urls_for_announcement(session, run.announcement_id)
            image_url = images.get(run.announcement_id)
        elif target_recording is not None:
            urls = [target_recording.url]

    try:
        text, entities = post_edit.render_preview(template, urls, media_kind=media_kind)
        preview_html = _preview_html(text, entities)
    except ValueError as exc:
        text = f"Ошибка шаблона: {exc}"
        preview_html = escape(text)

    return PostStreamView(
        version=version,
        settings=_settings_view(settings_row),
        target=(
            _run_view(
                target_row,
                run_recordings.get(int(target_row[0].id), []),
            )
            if target_row is not None
            else None
        ),
        runs=[_run_view(row, run_recordings.get(int(row[0].id), [])) for row in runs],
        announcements=[
            _announcement_view(
                post,
                image_url=images.get(int(post.id)),
                binding_rows=bindings.get(int(post.id), []),
            )
            for post in posts
        ],
        preview=_preview_view(
            text=text,
            html=preview_html,
            media_kind=media_kind,
            image_url=image_url,
            vod_urls=urls,
            is_sample=not bool(urls),
        ),
        operations=[_operation_view(operation) for operation in operations],
        runs_total=runs_total,
        announcements_total=announcements_total,
        runs_offset=runs_offset,
        runs_limit=runs_limit,
        announcements_offset=announcements_offset,
        announcements_limit=announcements_limit,
        announcement_search=announcement_search,
    )


@router.get("", response_model=PostStreamView)
async def get_post_stream(
    session: SessionDep,
    _user: EditorDep,
    run_id: int | None = Query(None),
    runs_offset: int = Query(0, ge=0),
    runs_limit: int = Query(30, ge=1, le=100),
    announcements_offset: int = Query(0, ge=0),
    announcements_limit: int = Query(50, ge=1, le=100),
    announcement_search: str | None = Query(None, max_length=100),
) -> PostStreamView:
    return await _build_state(
        session,
        run_id=run_id,
        runs_offset=runs_offset,
        runs_limit=runs_limit,
        announcements_offset=announcements_offset,
        announcements_limit=announcements_limit,
        announcement_search=announcement_search,
    )


@router.get("/version", response_model=PostStreamVersion)
async def get_post_stream_version(
    session: SessionDep, _user: EditorDep, run_id: int | None = None,
) -> PostStreamVersion:
    return PostStreamVersion(version=await repo.panel_version(session, run_id))


@router.post("/preview", response_model=PreviewView)
async def preview_post_template(
    body: TemplatePreviewIn,
    session: SessionDep,
    _user: EditorDep,
) -> PreviewView:
    """Render a draft locally on the server without saving or calling Telegram."""
    row = await repo.get_run(session, body.run_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Стрим не найден.")
    run, _stream, recording = row
    media_kind = None
    image_url = None
    urls: list[str] = []
    if run.announcement_id is not None:
        post = await repo.get_announcement(session, run.announcement_id)
        if post is not None:
            media_kind = post.media_kind
            urls = await repo.urls_for_announcement(session, run.announcement_id)
            image_url = (await repo.announcement_images(session, [post.id])).get(post.id)
    elif recording is not None:
        urls = [recording.url]

    template = post_edit.PostEditTemplate(
        header=body.header,
        item=body.item,
        separator=body.separator,
        footer=body.footer,
        link_label=body.link_label,
    )
    try:
        text, entities = post_edit.render_preview(
            template,
            urls,
            media_kind=media_kind,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return _preview_view(
        text=text,
        html=_preview_html(text, entities),
        media_kind=media_kind,
        image_url=image_url,
        vod_urls=urls,
        is_sample=not bool(urls),
    )


@router.patch("/settings", response_model=PostEditSettingsView)
async def update_settings(
    body: PostEditSettingsPatch,
    session: SessionDep,
    user: EditorDep,
) -> PostEditSettingsView:
    row = await repo.get_settings(session)
    values = body.model_dump(exclude_unset=True)
    for key, value in values.items():
        if value is not None:
            setattr(row, key, value)

    template = post_edit_store.template_from_settings(row)
    errors = post_edit.validate_template(template)
    if errors:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="; ".join(errors))

    row.updated_at = utc_now_naive()
    row.updated_by_user_id = user.user_id
    if "delay_seconds" in values:
        await post_edit_store.reschedule_waiting(session, row.delay_seconds)
    await session.commit()
    return _settings_view(row)


@router.post("/settings/reset", response_model=PostEditSettingsView)
async def reset_settings(session: SessionDep, user: EditorDep) -> PostEditSettingsView:
    row = await repo.get_settings(session)
    row.delay_seconds = post_edit.DEFAULT_DELAY_SECONDS
    row.header = post_edit.DEFAULT_HEADER
    row.item = post_edit.DEFAULT_ITEM
    row.separator = post_edit.DEFAULT_SEPARATOR
    row.footer = post_edit.DEFAULT_FOOTER
    row.link_label = post_edit.DEFAULT_LINK_LABEL
    row.updated_at = utc_now_naive()
    row.updated_by_user_id = user.user_id
    await post_edit_store.reschedule_waiting(session, row.delay_seconds)
    await session.commit()
    return _settings_view(row)


@router.put("/target", response_model=ActionAcceptedOut)
async def set_target(
    body: SetTargetIn,
    session: SessionDep,
    _user: EditorDep,
) -> ActionAcceptedOut:
    run = await _editable_run(session, body.run_id)
    post = await repo.get_announcement(session, body.announcement_id)
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Пост не найден.")
    if post.status == "skipped" or post.manually_edited:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Этот пост изменён вручную и недоступен для правки.",
        )

    settings_row = await repo.get_settings(session)
    active_run = await _resolve_run_for_post(
        session,
        run=run,
        post=post,
        delay_seconds=settings_row.delay_seconds,
        run_id=body.run_id,
        announcement_id=body.announcement_id,
    )
    await session.commit()
    active_run_id = getattr(active_run, "id", body.run_id)
    message = (
        "Пост выбран для найденного стрима."
        if active_run_id != getattr(run, "id", body.run_id)
        else "Пост выбран."
    )
    return ActionAcceptedOut(accepted=True, message=message, run_id=active_run_id)


@router.post("/publish", response_model=ActionAcceptedOut)
async def publish_now(
    body: RunActionIn,
    session: SessionDep,
    _user: EditorDep,
) -> ActionAcceptedOut:
    run = await _editable_run(session, body.run_id)
    if run.announcement_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Сначала выберите пост.")
    if run.status == "edited":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Пост уже отредактирован.")

    post = await repo.get_announcement(session, run.announcement_id)
    if post is None or post.manually_edited or post.status == "skipped":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Пост изменён вручную и недоступен для правки.",
        )

    if not await vod_jobs.request_publish(session, run.id, _user.user_id):
        raise _conflict()
    await session.commit()
    return ActionAcceptedOut(accepted=True, message="Публикация поставлена в очередь.")


@router.post("/undo", response_model=ActionAcceptedOut)
async def undo(
    body: RunActionIn,
    session: SessionDep,
    _user: EditorDep,
) -> ActionAcceptedOut:
    run = await _editable_run(session, body.run_id)
    operation = await repo.latest_applied_operation(session, run.id)
    if operation is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Нет правки для отмены.")

    if not await vod_jobs.request_undo(session, run.id, _user.user_id):
        raise _conflict()
    await session.commit()
    return ActionAcceptedOut(accepted=True, message="Отмена поставлена в очередь.")


@router.post("/restore", response_model=ActionAcceptedOut)
async def restore_original(
    body: RunActionIn,
    session: SessionDep,
    _user: EditorDep,
) -> ActionAcceptedOut:
    run = await _editable_run(session, body.run_id)
    if run.announcement_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Сначала выберите пост.")

    post = await repo.get_announcement(session, run.announcement_id)
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Пост не найден.")
    if post.manually_edited or post.status == "skipped":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Пост изменён вручную и недоступен для восстановления.",
        )
    text, entities = announcements.original_of(post)
    if text is None and not entities:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Оригинал поста не сохранён.")

    if not await vod_jobs.request_restore(session, run.id, _user.user_id):
        raise _conflict()
    await session.commit()
    return ActionAcceptedOut(accepted=True, message="Восстановление оригинала поставлено в очередь.")


@router.post("/review", response_model=ActionAcceptedOut)
async def review_edit(body: ReviewIn, session: SessionDep, user: EditorDep) -> ActionAcceptedOut:
    row = await repo.get_run(session, body.run_id, lock=True)
    if not row:
        raise HTTPException(status_code=404, detail="Стрим не найден.")
    if not await edit_queue.review(session, row[0], body.operation_id, body.outcome, user.user_id):
        raise HTTPException(status_code=409, detail="Состояние поста изменилось. Обновите данные и сверьте пост.")
    await session.commit()
    return ActionAcceptedOut(accepted=True, message="Сверка сохранена. Запросов в Telegram не было.")


async def _twitch_lookup(stream_id: str):
    async with twitch_http.client() as http:
        return await fetch_vod_for_stream(
            session=http,
            channel_login=settings.TWITCH_PRIMARY_CHANNEL,
            stream_id=stream_id,
            client_id=settings.CLIENT_ID,
        )


async def vod_lookup():
    return _twitch_lookup if settings.CLIENT_ID and settings.TWITCH_PRIMARY_CHANNEL else None


@router.post("/check-vod", response_model=VodCheckOut)
async def check_vod(
    body: RunActionIn,
    session: SessionDep,
    _user: EditorDep,
    lookup=Depends(vod_lookup),
) -> VodCheckOut:
    run = await _editable_run(session, body.run_id)
    checked_at = utc_now_naive()

    if run.announcement_id is not None:
        post = await repo.get_announcement(session, run.announcement_id)
        if post is not None:
            settings_row = await repo.get_settings(session)
            run = await _resolve_run_for_post(
                session,
                run=run,
                post=post,
                delay_seconds=settings_row.delay_seconds,
            )

    if lookup is None:
        run.last_checked_at = checked_at
        await session.commit()
        return VodCheckOut(
            available=False,
            run_id=run.id,
            stream_id=run.stream_id,
            error="Twitch API не настроен",
            checked_at=checked_at,
        )

    await session.commit()
    version = (run.announcement_id, run.updated_at)
    try:
        vod = await lookup(run.stream_id)
    except Exception as exc:
        run = await _editable_run(session, run.id)
        run.last_checked_at = checked_at
        await session.commit()
        return VodCheckOut(
            available=False,
            run_id=run.id,
            stream_id=run.stream_id,
            error=str(exc) or type(exc).__name__,
            checked_at=checked_at,
        )

    run = await _editable_run(session, run.id)
    if (run.announcement_id, run.updated_at) != version:
        raise _conflict()
    run.last_checked_at = checked_at
    if vod is None or not vod.get("url"):
        await session.commit()
        return VodCheckOut(
            available=False,
            run_id=run.id,
            stream_id=run.stream_id,
            error="VOD not found in channel archive",
            checked_at=checked_at,
        )

    stream_db_id = await recording_service.ensure_stream(
        session,
        stream_db_id=run.stream_db_id,
        twitch_stream_id=run.stream_id,
        started_at=run.stream_started_at,
        ended_at=run.stream_ended_at,
    )
    if run.stream_db_id is None:
        run.stream_db_id = stream_db_id
    recording = await recording_service.upsert_from_vod(
        session,
        stream_id=stream_db_id,
        vod=vod,
    )
    if recording is not None:
        run.recording_id = recording.id
        run.status = "resolved" if run.status not in {"edited", "applying"} else run.status
        run.check_at = None
        run.last_error = None
    await session.commit()

    return VodCheckOut(
        available=True,
        run_id=run.id,
        stream_id=run.stream_id,
        recording_id=recording.id if recording is not None else None,
        twitch_video_id=recording.twitch_video_id if recording is not None else None,
        vod_url=vod.get("url"),
        duration_minutes=vod.get("duration_minutes"),
        checked_at=checked_at,
    )
