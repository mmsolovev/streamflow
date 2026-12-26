from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class LottoAction(BaseModel):
    action: Literal["open", "start", "draw", "cancel"]
    round_id: int | None
    turn: int = Field(ge=0, le=99)


class LottoPrize(BaseModel):
    ticket_id: int
    days: int = Field(ge=1, le=365)


class LottoVipDecision(BaseModel):
    ticket_id: int
    revision: int = Field(ge=0)
    decision: Literal["confirm", "manual"]


class Ticket(BaseModel):
    id: int
    name: str
    numbers: list[int]
    won: bool
    winning_cells: list[int]


class LottoWinner(BaseModel):
    id: int
    name: str
    round_id: int
    finished_at: datetime
    vip_until: datetime | None
    vip_status: str | None
    vip_revision: int


class LottoHistory(BaseModel):
    history: list[LottoWinner]
    next_before: int | None


class LottoState(LottoHistory):
    round_id: int | None
    status: str
    draws: list[int]
    tickets: list[Ticket]
