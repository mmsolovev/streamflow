"""Streams endpoints."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, status

from backend.deps import EditorDep, SessionDep, StreamerOrAdminDep
from backend.repositories import streams as repo
from backend.repositories.list_query import parse_list_query
from backend.schemas.common import Page
from backend.schemas.stream import (
    CurrentStreamView,
    StreamParticipantActionOut,
    StreamParticipantAddIn,
    StreamParticipantDeleteOut,
    StreamTagsUpdateIn,
    StreamTagsView,
    StreamView,
)

router = APIRouter(prefix="/streams", tags=["streams"])


def _view(item: dict) -> StreamView:
    return StreamView(
        id=item["id"],
        started_at=item["started_at"],
        ended_at=item["ended_at"],
        duration_minutes=item["duration_minutes"],
        duration_hours=round((item["duration_minutes"] or 0) / 60, 1),
        title=item["title"],
        games=item["games"],
        tags=item["tags"],
        participants=item["participants"],
        vod_url=item["vod_url"],
        vod_urls=item.get("vod_urls")
        or ([item["vod_url"]] if item["vod_url"] else []),
        avg_viewers=item["avg_viewers"],
        max_viewers=item["max_viewers"],
    )


@router.get("/filters", response_model=dict)
async def streams_filter_options(session: SessionDep) -> dict:
    """Доступные значения тегов — для меню фильтров раздела «Стримы»."""
    return await repo.list_streams_filter_options(session)


@router.get("", response_model=Page[StreamView])
async def list_streams(
    session: SessionDep,
    search: str | None = Query(None, max_length=64),
    sort: str | None = Query(None, max_length=32),
    direction: str | None = Query(None, pattern="^(asc|desc)$"),
    filters: list[str] = Query(default=[]),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    stream_id: int | None = Query(None, ge=1),
    date: datetime | None = Query(None, description="Фильтр по конкретному дню (ISO)"),
    from_: datetime | None = Query(None, alias="from", description="Начало окна (ISO)"),
    to: datetime | None = Query(None, description="Конец окна (ISO, включительно)"),
) -> Page[StreamView]:
    date_from = date or from_
    query = parse_list_query(
        search=search,
        sort=sort,
        direction=direction,
        filters=filters,
        default_direction="desc",
    )
    items, total, total_all, aggregates = await repo.list_streams(
        session,
        limit=limit,
        offset=offset,
        date_from=date_from,
        date_to=to,
        stream_id=stream_id,
        query=query,
    )
    return Page[StreamView](
        items=[_view(item) for item in items],
        total=total,
        total_all=total_all,
        aggregates=aggregates,
        limit=limit,
        offset=offset,
    )


@router.get("/current", response_model=CurrentStreamView | None)
async def get_current_stream(session: SessionDep) -> CurrentStreamView | None:
    """Текущий эфир, если runtime-коллектор недавно сохранял его сэмплы."""
    item = await repo.get_current_stream(session)
    return CurrentStreamView(**item) if item else None


@router.get("/{stream_id}", response_model=StreamView)
async def get_stream(stream_id: int, session: SessionDep) -> StreamView:
    item = await repo.get_stream(session, stream_id)
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Стрим не найден.")
    return _view(item)


@router.get("/{stream_id}/tags", response_model=StreamTagsView)
async def get_stream_tags(stream_id: int, session: SessionDep) -> StreamTagsView:
    item = await repo.get_stream_tags(session, stream_id)
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Стрим не найден.")
    return StreamTagsView(**item)


@router.patch("/{stream_id}/tags", response_model=StreamTagsView)
async def update_stream_tags(
    stream_id: int,
    body: StreamTagsUpdateIn,
    session: SessionDep,
    _actor: EditorDep,
) -> StreamTagsView:
    try:
        item = await repo.update_stream_tags(
            session, stream_id, body.tags, expected_tags=body.expected_tags, reset_tags=body.reset_tags,
        )
    except repo.StreamTagsChanged as exc:
        raise HTTPException(status_code=409, detail={
            "code": "stream_tags_changed",
            "message": "Теги изменились. Откройте редактор заново.",
        }) from exc
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Стрим не найден.")
    await session.commit()
    return StreamTagsView(**item)

@router.post("/{stream_id}/participants", response_model=StreamParticipantActionOut)
async def add_stream_participant(
    stream_id: int,
    body: StreamParticipantAddIn,
    session: SessionDep,
    _user: StreamerOrAdminDep,
) -> StreamParticipantActionOut:
    participant = await repo.add_stream_participant(
        session, stream_id, body.user_login
    )
    if participant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Стрим или пользователь не найден.",
        )
    return StreamParticipantActionOut(
        outcome="added",
        message="Участник добавлен.",
        participant=participant,
    )


@router.delete(
    "/{stream_id}/participants/{user_id}", response_model=StreamParticipantDeleteOut
)
async def delete_stream_participant(
    stream_id: int,
    user_id: int,
    session: SessionDep,
    _user: StreamerOrAdminDep,
) -> StreamParticipantDeleteOut:
    if not await repo.remove_stream_participant(session, stream_id, user_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Участник на этом стриме не найден.",
        )
    return StreamParticipantDeleteOut(
        outcome="deleted", message="Участник удалён."
    )
