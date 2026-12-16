"""Authenticated chat log endpoints."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Query

from backend.deps import CurrentActorDep, SessionDep, StreamerIdDep
from backend.repositories import chat_logs as repo
from backend.schemas.chat_log import ChatLogView
from backend.schemas.common import Page

router = APIRouter(prefix="/chat-logs", tags=["chat-logs"])


@router.get("", response_model=Page[ChatLogView])
async def list_chat_logs(
    session: SessionDep,
    actor: CurrentActorDep,
    streamer_id: StreamerIdDep,
    log_date: date | None = Query(None, alias="date"),
    user: str | None = Query(None, max_length=128),
    text: str | None = Query(None, max_length=256),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> Page[ChatLogView]:
    selected_date = log_date or date.today()
    items, total = await repo.list_chat_logs(
        session,
        actor=actor,
        streamer_id=streamer_id,
        log_date=selected_date,
        user_login=user,
        text=text,
        limit=limit,
        offset=offset,
    )
    return Page[ChatLogView](
        items=[ChatLogView(**item) for item in items],
        total=total,
        total_all=total,
        limit=limit,
        offset=offset,
    )

