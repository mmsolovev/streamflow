"""Channel VIP roster and administrative reward controls."""
from __future__ import annotations

from typing import Annotated, Callable

from fastapi import APIRouter, Depends, HTTPException, Request, status

from backend.deps import AdminDep, SessionDep
from backend.repositories.vip import roster
from backend.schemas.vip import VipRoster, VipStealSettingsUpdate, VipStealStateUpdate, VipStealStatus
from services.vip_steal_service import (
    channel_client,
    get_vip_status,
    set_vip_enabled,
    update_vip_settings,
)

router = APIRouter(prefix="/vip", tags=["vip"])


def vip_client():
    return None


ClientFactory = Annotated[Callable | None, Depends(vip_client)]


def channel_status(data, client):
    if client is not None:
        data["token_connected"] = True
    return VipStealStatus(**data)


@router.get("/members")
async def members(request: Request, session: SessionDep, _admin: AdminDep, client: ClientFactory) -> VipRoster:
    try:
        api, channel = await (client or channel_client)(session)
        viewers = await api.list_vips(channel)
    except LookupError as exc:
        raise HTTPException(409, detail={
            "code": "streamer_token_required", "message": "Подключите аккаунт стримера для загрузки VIP.",
        }) from exc
    except Exception as exc:
        raise HTTPException(502, detail={
            "code": "twitch_error", "message": "Не удалось получить список VIP. Проверьте подключение Twitch.",
        }) from exc
    if worker := getattr(request.app.state, "styles", None):
        worker.request(row["user_id"] for row in viewers)
    return await roster(session, channel, viewers)


@router.get("/status", response_model=VipStealStatus)
async def vip_status(session: SessionDep, _admin: AdminDep, client: ClientFactory) -> VipStealStatus:
    return channel_status(await get_vip_status(session), client)


@router.patch("/status", response_model=VipStealStatus)
async def update_vip_status(
    body: VipStealStateUpdate,
    session: SessionDep,
    _admin: AdminDep,
    client: ClientFactory,
) -> VipStealStatus:
    try:
        result = await set_vip_enabled(session, body.enabled, client_factory=client)
    except Exception as exc:
        await session.rollback()
        message = str(exc)
        if "authorization" in message.lower() or "token" in message.lower():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "streamer_token_required",
                    "message": "Сначала подключите streamer-токен Twitch с нужными правами.",
                },
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "twitch_error", "message": "Не удалось синхронизировать VIP-награды Twitch."},
        ) from exc
    return channel_status(result, client)


@router.patch("/settings", response_model=VipStealStatus)
async def update_vip_settings_route(
    body: VipStealSettingsUpdate,
    session: SessionDep,
    _admin: AdminDep,
    client: ClientFactory,
) -> VipStealStatus:
    try:
        result = await update_vip_settings(session, body.model_dump(exclude_none=True), client_factory=client)
    except Exception as exc:
        await session.rollback()
        message = str(exc)
        if "authorization" in message.lower() or "token" in message.lower():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "streamer_token_required",
                    "message": "Для изменения активных Twitch-наград нужен streamer-токен.",
                },
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "twitch_error", "message": "Не удалось синхронизировать настройки VIP-наград Twitch."},
        ) from exc
    return channel_status(result, client)
