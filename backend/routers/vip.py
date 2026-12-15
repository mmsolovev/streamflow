"""Administrative status and switch for the VIP theft mechanic."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from backend.deps import AdminDep, SessionDep
from backend.schemas.vip import VipStealSettingsUpdate, VipStealStateUpdate, VipStealStatus
from services.vip_steal_service import (
    get_vip_status,
    set_vip_enabled,
    update_vip_settings,
)

router = APIRouter(prefix="/vip", tags=["vip"])


@router.get("/status", response_model=VipStealStatus)
async def vip_status(session: SessionDep, _admin: AdminDep) -> VipStealStatus:
    return VipStealStatus(**await get_vip_status(session))


@router.patch("/status", response_model=VipStealStatus)
async def update_vip_status(
    body: VipStealStateUpdate,
    session: SessionDep,
    _admin: AdminDep,
) -> VipStealStatus:
    try:
        result = await set_vip_enabled(session, body.enabled)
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
    return VipStealStatus(**result)


@router.patch("/settings", response_model=VipStealStatus)
async def update_vip_settings_route(
    body: VipStealSettingsUpdate,
    session: SessionDep,
    _admin: AdminDep,
) -> VipStealStatus:
    try:
        result = await update_vip_settings(session, body.model_dump(exclude_none=True))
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
    return VipStealStatus(**result)
