"""Public endpoints for Twitch recordings and clips."""

from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse

from backend.deps import EditorDep, SessionDep
from backend.repositories import media as repo
from backend.schemas.common import Page
from backend.schemas.media import (
    ClipTagsUpdateIn,
    ClipTagsView,
    ClipView,
    MediaFilterOption,
    MediaFilterOptions,
    MediaUrlIn,
    RecordingCreateIn,
    RecordingCreateOut,
    RecordingUpdateIn,
    RecordingPreviewOut,
    RecordingStreamOption,
    RecordingView,
    SocialLinkView,
)
from database.models import MediaAsset, Stream, StreamRecording, StreamRecordingMedia
from services import recording_service
from services.media_asset_service import (
    MAX_IMAGE_BYTES,
    asset_file_path,
    create_file_asset,
    get_or_create_url_asset,
    public_asset_url,
    set_recording_media,
)
from sqlalchemy import select

router = APIRouter(prefix="/media", tags=["media"])


@router.get("/filters", response_model=MediaFilterOptions)
async def list_media_filters(
    session: SessionDep,
    section: str = Query(..., pattern="^(recordings|clips)$"),
) -> MediaFilterOptions:
    result = await repo.list_filter_options(session, section=section)
    return MediaFilterOptions(**result)


@router.get("/social-links", response_model=list[SocialLinkView])
async def social_links(session: SessionDep) -> list[SocialLinkView]:
    from backend.repositories.media_assets import list_social_links

    return [
        SocialLinkView(**item)
        for item in await list_social_links(session)
    ]


@router.get("/assets/{asset_id}/content")
async def media_asset_content(asset_id: int, session: SessionDep):
    asset = await session.get(MediaAsset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Файл не найден.")
    if asset.storage_kind == "url":
        raise HTTPException(status_code=404, detail="Для внешней ссылки нет локального файла.")
    try:
        path: Path = asset_file_path(asset)
    except ValueError as error:
        raise HTTPException(status_code=404, detail="Файл не найден.") from error
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Файл не найден.")
    return FileResponse(
        path,
        media_type=asset.mime_type or "application/octet-stream",
        filename=asset.original_filename,
        content_disposition_type="inline",
    )


@router.put(
    "/recordings/{recording_id}/preview/url",
    response_model=RecordingPreviewOut,
)
async def set_recording_preview_url(
    recording_id: int,
    body: MediaUrlIn,
    session: SessionDep,
    actor: EditorDep,
) -> RecordingPreviewOut:
    recording = await session.get(StreamRecording, recording_id)
    if recording is None:
        raise HTTPException(status_code=404, detail="Запись не найдена.")
    try:
        asset = await get_or_create_url_asset(
            session,
            url=body.url,
            source="manual",
            created_by=actor.user_id,
        )
        await set_recording_media(
            session,
            recording_id=recording_id,
            asset=asset,
            role="manual_preview",
        )
        await session.commit()
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return RecordingPreviewOut(
        recording_id=recording_id,
        thumbnail_url=public_asset_url(asset),
        message="Превью записи обновлено.",
    )


@router.post(
    "/recordings/{recording_id}/preview/file",
    response_model=RecordingPreviewOut,
)
async def upload_recording_preview(
    recording_id: int,
    session: SessionDep,
    actor: EditorDep,
    file: UploadFile = File(...),
) -> RecordingPreviewOut:
    recording = await session.get(StreamRecording, recording_id)
    if recording is None:
        raise HTTPException(status_code=404, detail="Запись не найдена.")
    try:
        data = await file.read(MAX_IMAGE_BYTES + 1)
        asset = await create_file_asset(
            session,
            data=data,
            filename=file.filename,
            source="manual",
            created_by=actor.user_id,
        )
        await set_recording_media(
            session,
            recording_id=recording_id,
            asset=asset,
            role="manual_preview",
        )
        await session.commit()
    except ValueError as error:
        await session.rollback()
        raise HTTPException(status_code=422, detail=str(error)) from error
    return RecordingPreviewOut(
        recording_id=recording_id,
        thumbnail_url=public_asset_url(asset),
        message="Превью записи загружено.",
    )


@router.delete("/recordings/{recording_id}/preview", status_code=status.HTTP_204_NO_CONTENT)
async def delete_recording_preview(
    recording_id: int,
    session: SessionDep,
    _actor: EditorDep,
) -> None:
    recording = await session.get(StreamRecording, recording_id)
    if recording is None:
        raise HTTPException(status_code=404, detail="Запись не найдена.")
    link = (
        await session.execute(
            select(StreamRecordingMedia).where(
                StreamRecordingMedia.recording_id == recording_id,
                StreamRecordingMedia.role == "manual_preview",
            )
        )
    ).scalar_one_or_none()
    if link is not None:
        await session.delete(link)
        await session.commit()


@router.get("/recordings/streams", response_model=list[RecordingStreamOption])
async def list_recording_streams(session: SessionDep) -> list[RecordingStreamOption]:
    return [
        RecordingStreamOption(**item)
        for item in await repo.list_recording_stream_options(session)
    ]


@router.post("/recordings", response_model=RecordingCreateOut, status_code=status.HTTP_201_CREATED)
async def create_manual_recording(
    body: RecordingCreateIn,
    session: SessionDep,
    _actor: EditorDep,
) -> RecordingCreateOut:
    stream = await session.get(Stream, body.stream_id)
    if stream is None:
        raise HTTPException(status_code=404, detail="Стрим не найден.")
    url = body.url.strip()
    parsed_source = repo.detect_recording_source(url)
    if parsed_source not in {"manual_twitch", "youtube", "boosty"}:
        raise HTTPException(
            status_code=422,
            detail="Разрешены только ссылки Twitch, YouTube или Boosty.",
        )
    if not url.lower().startswith(("http://", "https://")):
        raise HTTPException(status_code=422, detail="Ссылка должна начинаться с http:// или https://.")
    recording = await recording_service.upsert_recording(
        session,
        stream_id=int(stream.id),
        source="manual",
        url=url,
        title=stream.title or "Ручная запись",
        recorded_at=stream.started_at,
        is_available=True,
    )
    if recording is None:
        raise HTTPException(status_code=422, detail="Не удалось создать запись.")
    await session.commit()
    return RecordingCreateOut(
        id=int(recording.id),
        source=str(recording.source),
        url=recording.url,
        stream_id=int(recording.stream_id),
    )


@router.patch("/recordings/{recording_id}", response_model=RecordingCreateOut)
async def update_manual_recording(
    recording_id: int,
    body: RecordingUpdateIn,
    session: SessionDep,
    _actor: EditorDep,
) -> RecordingCreateOut:
    recording = await session.get(StreamRecording, recording_id)
    if recording is None:
        raise HTTPException(status_code=404, detail="Запись не найдена.")
    if recording.source != "manual":
        raise HTTPException(status_code=409, detail="Автоматическую Twitch-запись нельзя редактировать здесь.")
    stream = await session.get(Stream, body.stream_id)
    if stream is None:
        raise HTTPException(status_code=404, detail="Стрим не найден.")
    url = body.url.strip()
    if repo.detect_recording_source(url) not in {"manual_twitch", "youtube", "boosty"}:
        raise HTTPException(status_code=422, detail="Разрешены только ссылки Twitch, YouTube или Boosty.")
    if not url.lower().startswith(("http://", "https://")):
        raise HTTPException(status_code=422, detail="Ссылка должна начинаться с http:// или https://.")
    recording.stream_id = int(stream.id)
    recording.url = url
    recording.twitch_video_id = recording_service.parse_video_id(url)
    recording.title = stream.title or "Ручная запись"
    recording.recorded_at = stream.started_at
    recording.updated_at = recording_service.utcnow()
    await session.commit()
    return RecordingCreateOut(
        id=int(recording.id),
        source=str(recording.source),
        url=recording.url,
        stream_id=int(recording.stream_id),
    )


@router.delete("/recordings/{recording_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_manual_recording(
    recording_id: int,
    session: SessionDep,
    _actor: EditorDep,
) -> None:
    recording = await session.get(StreamRecording, recording_id)
    if recording is None:
        raise HTTPException(status_code=404, detail="Запись не найдена.")
    if recording.source != "manual":
        raise HTTPException(status_code=409, detail="Автоматическую Twitch-запись нельзя удалить здесь.")
    await session.delete(recording)
    await session.commit()


@router.get("/recordings", response_model=Page[RecordingView])
async def list_recordings(
    session: SessionDep,
    search: str | None = Query(None, max_length=100),
    sort: str = Query("date", pattern="^(date|views|title|duration)$"),
    direction: str = Query("desc", pattern="^(asc|desc)$"),
    filters: list[str] = Query(default=[]),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[RecordingView]:
    items, total, total_all = await repo.list_recordings(
        session,
        limit=limit,
        offset=offset,
        search=search,
        sort=sort,
        direction=direction,
        filters=filters,
    )
    return Page[RecordingView](
        items=[RecordingView(**item) for item in items],
        total=total,
        total_all=total_all,
        limit=limit,
        offset=offset,
    )


@router.get("/clips", response_model=Page[ClipView])
async def list_clips(
    session: SessionDep,
    period: str = Query("week", pattern="^(day|week|month|all)$"),
    search: str | None = Query(None, max_length=100),
    sort: str = Query("views", pattern="^(date|views|title|duration)$"),
    direction: str = Query("desc", pattern="^(asc|desc)$"),
    filters: list[str] = Query(default=[]),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[ClipView]:
    items, total, total_all = await repo.list_clips(
        session,
        limit=limit,
        offset=offset,
        period=period,
        search=search,
        sort=sort,
        direction=direction,
        filters=filters,
    )
    return Page[ClipView](
        items=[ClipView(**item) for item in items],
        total=total,
        total_all=total_all,
        limit=limit,
        offset=offset,
    )


@router.get("/clips/tags/options", response_model=list[MediaFilterOption])
async def list_clip_tag_options(session: SessionDep) -> list[MediaFilterOption]:
    return [
        MediaFilterOption(**item)
        for item in await repo.list_clip_tag_options(session)
    ]


@router.get("/clips/{clip_id}/tags", response_model=ClipTagsView)
async def get_clip_tags(clip_id: int, session: SessionDep) -> ClipTagsView:
    item = await repo.get_clip_tags(session, clip_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Клип не найден.")
    return ClipTagsView(**item)


@router.patch("/clips/{clip_id}/tags", response_model=ClipTagsView)
async def update_clip_tags(
    clip_id: int,
    body: ClipTagsUpdateIn,
    session: SessionDep,
    _actor: EditorDep,
) -> ClipTagsView:
    item = await repo.update_clip_tags(session, clip_id, body.tags)
    if item is None:
        raise HTTPException(status_code=404, detail="Клип не найден.")
    await session.commit()
    return ClipTagsView(**item)
