"""Administrative control for the 7TV Channel Points integration."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from backend.deps import AdminDep, SessionDep
from backend.schemas.seventv import SevenTvSettingsUpdate, SevenTvStateUpdate, SevenTvStatus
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
