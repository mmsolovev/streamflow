"""Administrative control for the 7TV Channel Points integration."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

import aiohttp
from fastapi import APIRouter, Depends, HTTPException, Query, status

from pydantic import AwareDatetime

from backend.deps import AdminDep, SessionDep, StreamerIdDep
from backend.repositories.seventv import count_mentions, search_history, usage_history
from backend.schemas.seventv import (
    SevenTvHistory, SevenTvPopularity, SevenTvSearch, SevenTvSet, SevenTvSetChoice,
    SevenTvSettingsUpdate, SevenTvStateUpdate, SevenTvStatus,
)
from database.models import User
from services.shared_requests import shared_read
from services.seventv_catalog import Catalog
from services.seventv_usage import active_periods, usage_windows
from services.seventv_service import (
    SevenTvError,
    get_seventv_status,
    set_seventv_enabled,
    update_seventv_settings,
)

router = APIRouter(prefix="/7tv", tags=["7tv"])


def _integration_error(exc: Exception) -> HTTPException:
    message = str(exc)
    if "SEVENTV_TOKEN" in message:
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "seventv_token_required",
                "message": "Добавьте отдельный JWT-токен 7TV аккаунта mishgan_sol в SEVENTV_TOKEN.",
            },
        )
    if "streamer" in message.lower() or "authorization" in message.lower() or "token" in message.lower():
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "streamer_token_required",
                "message": "Сначала подключите streamer-токен Twitch с правами управления Channel Points.",
            },
        )
    if "набор" in message.lower():
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "seventv_emote_set_required", "message": message},
        )
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail={"code": "seventv_error", "message": "7TV или Twitch не приняли настройки интеграции."},
    )


@router.get("/status", response_model=SevenTvStatus)
async def seventv_status(session: SessionDep, _admin: AdminDep) -> SevenTvStatus:
    return SevenTvStatus(**await get_seventv_status(session))


@router.patch("/status", response_model=SevenTvStatus)
async def update_seventv_status(
    body: SevenTvStateUpdate,
    session: SessionDep,
    _admin: AdminDep,
) -> SevenTvStatus:
    try:
        return SevenTvStatus(**await set_seventv_enabled(session, body.enabled))
    except SevenTvError as exc:
        await session.rollback()
        raise _integration_error(exc) from exc
    except Exception as exc:
        await session.rollback()
        raise _integration_error(exc) from exc


@router.patch("/settings", response_model=SevenTvStatus)
async def update_seventv_settings_route(
    body: SevenTvSettingsUpdate,
    session: SessionDep,
    _admin: AdminDep,
) -> SevenTvStatus:
    try:
        return SevenTvStatus(**await update_seventv_settings(session, body.model_dump(exclude_none=True)))
    except SevenTvError as exc:
        await session.rollback()
        raise _integration_error(exc) from exc
    except Exception as exc:
        await session.rollback()
        raise _integration_error(exc) from exc


def catalog():
    return Catalog()


CatalogDep = Annotated[Catalog, Depends(catalog)]


async def _read(request):
    try:
        return await request
    except (SevenTvError, aiohttp.ClientError, TimeoutError, KeyError, ValueError, TypeError) as exc:
        raise HTTPException(502, detail={
            "code": "seventv_unavailable", "message": "Не удалось загрузить данные 7TV. Повторите позже.",
        }) from exc


async def _channel(session, streamer_id: int) -> str | None:
    streamer = await session.get(User, streamer_id)
    channel = streamer.twitch_user_id if streamer else None
    await session.commit()
    return channel


@router.get("/sets")
async def streamer_sets(
    session: SessionDep, _admin: AdminDep, provider: CatalogDep, streamer_id: StreamerIdDep,
) -> list[SevenTvSetChoice]:
    channel = await _channel(session, streamer_id)
    if not channel:
        return []
    choices = await shared_read("7tv-sets", (type(provider), channel), lambda: _read(provider.streamer_sets(channel)))
    return [SevenTvSetChoice(**item) for item in choices]


@router.get("/set")
async def emote_set(
    session: SessionDep, _admin: AdminDep, provider: CatalogDep,
    streamer_id: StreamerIdDep,
    set_id: str | None = Query(None, pattern=r"^[A-Za-z0-9_-]{20,40}$"),
) -> SevenTvSet:
    return await _load_set(session, provider, streamer_id, set_id)


async def _load_set(session, provider: Catalog, streamer_id: int, set_id: str | None) -> SevenTvSet:
    if not set_id:
        channel = await _channel(session, streamer_id)
        set_id = await shared_read("7tv-active", (type(provider), channel), lambda: _read(provider.active_id(channel))) if channel else None
        if not set_id:
            raise HTTPException(404, detail={
                "code": "no_active_set", "message": "У канала нет доступного активного набора 7TV.",
            })
    result = await shared_read("7tv-set", (type(provider), set_id), lambda: _read(provider.read_set(set_id)))
    if not result:
        raise HTTPException(404, detail={"code": "set_missing", "message": "Набор 7TV не найден."})
    return SevenTvSet(**result)


@router.get("/popularity")
async def popularity(
    session: SessionDep, _admin: AdminDep, provider: CatalogDep, streamer_id: StreamerIdDep,
    days: int | None = Query(None, ge=1, le=30),
    start: AwareDatetime | None = None, end: AwareDatetime | None = None,
    set_id: str | None = Query(None, pattern=r"^[A-Za-z0-9_-]{20,40}$"),
) -> SevenTvPopularity:
    if days is not None and start is None and end is None:
        until = datetime.now(UTC)
        since = until - timedelta(days=days)
    elif days is None and start and end and start < end:
        since, until = start.astimezone(UTC), end.astimezone(UTC)
    else:
        raise HTTPException(422, detail={
            "code": "invalid_period", "message": "Выберите число дней или укажите начало и конец периода.",
        })
    active = await _load_set(session, provider, streamer_id, None)
    snapshots = {active.id: active.items}
    if set_id and set_id != active.id:
        other = await _load_set(session, provider, streamer_id, set_id)
        snapshots[other.id] = other.items
    wanted = {item.id for items in snapshots.values() for item in items}
    start_utc, end_utc = since.replace(tzinfo=None), until.replace(tzinfo=None)
    switches, events, partial = await usage_history(session, streamer_id, start_utc)
    await session.commit()
    periods, gaps = active_periods(start_utc, end_utc, active.id, switches)
    # Include the same image under its aliases in previously active sets.
    # Limit external reads for long ranges. Older sets still have archived events.
    missing = [key for key in reversed(periods) if key not in snapshots]
    for key in missing[:4]:
        try:
            snapshots[key] = (await _load_set(session, provider, streamer_id, key)).items
        except HTTPException:
            partial = True
    windows, ambiguous = usage_windows(periods, events, snapshots, wanted)
    counts = await count_mentions(session, streamer_id, windows, start_utc, end_utc)
    return SevenTvPopularity(counts=counts, partial=partial or gaps or ambiguous or len(missing) > 4)


@router.get("/history")
async def history(
    session: SessionDep, _admin: AdminDep, streamer_id: StreamerIdDep,
    page: int = Query(1, ge=1, le=1000000), query: str = Query("", max_length=100),
    set_id: str | None = Query(None, pattern=r"^[A-Za-z0-9_-]{20,40}$"),
) -> SevenTvHistory:
    channel = await _channel(session, streamer_id)
    if not channel:
        return SevenTvHistory(items=[], has_more=False, total=0, synced_at=None, failed=True)
    return SevenTvHistory(**await search_history(session, channel, query.strip(), set_id, page))


@router.get("/search")
async def search(
    _admin: AdminDep, provider: CatalogDep,
    tag: str = Query(pattern=r"^[\w-]{1,50}$"),
    query: str = Query("", max_length=100), page: int = Query(1, ge=1, le=100),
) -> SevenTvSearch:
    params = tag.casefold(), query.strip(), page
    result = await shared_read("7tv-tag", (type(provider), params), lambda: _read(provider.search(*params)))
    return SevenTvSearch(**result)
