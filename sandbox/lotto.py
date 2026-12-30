"""Local-only players and prizes for the ordinary lotto board."""
from secrets import choice

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, insert, select

from backend.deps import SessionDep
from backend.repositories.lotto import state
from backend.routers.lotto import Host, announcer
from backend.schemas.lotto import LottoState
from database.models import LottoRound, LottoTicket
from sandbox import vip
from services.lotto_service import ticket_values

PREFIXES = ("Astro", "Pixel", "Mega", "Frost", "Turbo", "Cosmo", "Ultra", "Neon", "Lucky", "Mini")
ANIMALS = ("Fox", "Owl", "Cat", "Panda", "Koala", "Wolf", "Moose", "Otter", "Shark", "Raven")


class Fill(BaseModel):
    round_id: int
    count: int = Field(ge=1, le=500)


def mount(app):
    async def announce(_channel, message):
        app.state.local_chat.append("bot", "Бот", message)

    app.dependency_overrides[announcer] = lambda: announce
    vip.mount(app)

    @app.post("/api/sandbox/lotto/fill")
    async def fill(body: Fill, session: SessionDep, host: Host) -> LottoState:
        game = await session.scalar(
            select(LottoRound).where(LottoRound.id == body.round_id, LottoRound.status == "open")
            .with_for_update()
        )
        if not game:
            raise HTTPException(409, "Регистрация в этом раунде закрыта.")
        size = await session.scalar(
            select(func.count()).select_from(LottoTicket).where(LottoTicket.round_id == game.id)
        )
        if size + body.count > 500:
            raise HTTPException(409, "Для теста можно заполнить до 500 мест в раунде.")
        rows = [
            ticket_values(game.id, f"demo-{game.id}-{i}", f"{choice(PREFIXES)}{choice(ANIMALS)}_{i:03d}")
            for i in range(size + 1, size + body.count + 1)
        ]
        await session.execute(insert(LottoTicket), rows)
        await session.commit()
        app.state.local_chat.note(f"Лото №{game.id} · Добавлено тестовых участников — {body.count}.")
        return await state(session)
