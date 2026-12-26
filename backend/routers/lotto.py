from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response

from backend.deps import SessionDep, require_capability
from backend.repositories.lotto import history_page, state, version
from backend.schemas.lotto import LottoAction, LottoHistory, LottoPrize, LottoState, LottoVipDecision
from config.settings import TWITCH_PRIMARY_CHANNEL
from database.db import AsyncSessionLocal
from services import chat_sender, lotto_vip
from services.authz_service import Actor, Capability
from services.lotto_service import LottoConflict, advance
from services.shared_requests import shared_read

router = APIRouter(prefix="/interactive/lotto", tags=["lotto"])
Host = Annotated[Actor, Depends(require_capability(Capability.HOST_LOTTO))]


def announcer():
    return chat_sender.send_message


def vip_provider():
    return lotto_vip.grant


async def _snapshot(app) -> tuple[str, bytes]:
    # The shared task owns its session even when the first HTTP client disconnects.
    async with AsyncSessionLocal() as session:
        await session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        tag = await version(session)
        cached = getattr(app.state, "lotto_snapshot", None)
        if cached and cached[0] == tag:
            return cached
        game = await state(session)
    snapshot = tag, game.model_dump_json().encode()
    app.state.lotto_snapshot = snapshot
    return snapshot


@router.get("", response_model=LottoState, responses={304: {"description": "Раунд и призы не изменились"}})
async def get_lotto(request: Request) -> Response:
    tag, data = await shared_read("lotto", request.app, lambda: _snapshot(request.app))
    headers = {"ETag": tag, "Cache-Control": "private, no-cache"}
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304, headers=headers)
    return Response(data, media_type="application/json", headers=headers)


@router.get("/history")
async def get_history(session: SessionDep, before: Annotated[int, Query(gt=0)]) -> LottoHistory:
    return await history_page(session, before)


@router.post("")
async def play(body: LottoAction, session: SessionDep, host: Host, tasks: BackgroundTasks,
               announce: Callable = Depends(announcer)) -> LottoState:
    try:
        winners = await advance(session, body.action, body.round_id, body.turn)
    except LottoConflict as exc:
        raise HTTPException(409, detail={"code": "lotto_conflict", "message": str(exc)}) from exc
    if winners:
        tasks.add_task(announce, TWITCH_PRIMARY_CHANNEL,
                       f"Лото! Победитель — {winners[0]} 🎉")
    return await state(session)


@router.post("/vip")
async def prize(body: LottoPrize, session: SessionDep, host: Host,
                grant: Callable = Depends(vip_provider)) -> LottoState:
    try:
        await grant(session, body.ticket_id, body.days)
    except LottoConflict as exc:
        raise HTTPException(409, detail={"code": "lotto_conflict", "message": str(exc)}) from exc
    except Exception as exc:
        raise HTTPException(502, detail={
            "code": "lotto_vip_error",
            "message": "Twitch не подтвердил VIP. Проверьте статус в истории победителей и на Twitch.",
        }) from exc
    return await state(session)


@router.post("/vip/decision")
async def decide_prize(body: LottoVipDecision, session: SessionDep, host: Host) -> LottoState:
    try:
        await lotto_vip.decide(session, body.ticket_id, body.revision, body.decision)
    except LottoConflict as exc:
        raise HTTPException(409, detail={"code": "lotto_conflict", "message": str(exc)}) from exc
    return await state(session)
