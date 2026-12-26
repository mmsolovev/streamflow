from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.schemas.lotto import LottoHistory, LottoState, Ticket
from database.models import LottoRound, LottoTicket
from services.lotto_service import winning_cells

PAGE_SIZE = 20


async def version(session: AsyncSession) -> str:
    # Registration is append-only. Count also catches concurrent inserts that commit
    # out of ID order. Every VIP transition increments the corresponding revision.
    registrations = (
        select(func.count()).select_from(LottoTicket)
        .where(LottoTicket.round_id == LottoRound.id).scalar_subquery()
    )
    revisions = (
        select(func.coalesce(func.sum(LottoTicket.vip_revision), 0))
        .where(LottoTicket.won.is_(True)).scalar_subquery()
    )
    row = (await session.execute(
        select(LottoRound.id, LottoRound.opened_at, LottoRound.status,
               func.jsonb_array_length(LottoRound.draws), registrations, revisions)
        .order_by(LottoRound.id.desc()).limit(1)
    )).first()
    if not row:
        return 'W/"lotto-1-empty"'
    rid, opened, status, turns, count, vip = row
    return f'W/"lotto-1-{rid}-{opened.isoformat()}-{status}-{turns}-{count}-{vip}"'


async def history_page(session: AsyncSession, before: int | None = None) -> LottoHistory:
    # A round has a single winner, even if several tickets finish on the same draw.
    query = (
        select(LottoTicket.id, LottoTicket.name, LottoTicket.round_id, LottoRound.finished_at,
               LottoTicket.vip_status, LottoTicket.vip_until, LottoTicket.vip_revision)
        .join(LottoRound).where(LottoTicket.won.is_(True))
        .order_by(LottoTicket.round_id.desc(), LottoTicket.id.desc()).limit(PAGE_SIZE + 1)
    )
    if before is not None:
        query = query.where(LottoTicket.round_id < before)
    rows = (await session.execute(query)).mappings().all()
    return LottoHistory(history=rows[:PAGE_SIZE],
                        next_before=rows[PAGE_SIZE - 1]["round_id"] if len(rows) > PAGE_SIZE else None)


async def state(session: AsyncSession) -> LottoState:
    game = (await session.execute(
        select(LottoRound.id, LottoRound.status, LottoRound.draws)
        .order_by(LottoRound.id.desc()).limit(1)
    )).first()
    tickets = []
    if game and game.status != "cancelled":
        drawn = set(game.draws)
        rows = await session.execute(
            select(LottoTicket.id, LottoTicket.name, LottoTicket.numbers, LottoTicket.won)
            .where(LottoTicket.round_id == game.id).order_by(LottoTicket.id)
        )
        for row in rows:
            cells = winning_cells(row.numbers, drawn) if row.won and game.status == "finished" else []
            tickets.append(Ticket(id=row.id, name=row.name, numbers=row.numbers,
                                  won=bool(cells), winning_cells=cells))
    page = await history_page(session)
    return LottoState(
        status=game.status if game else "idle", round_id=game.id if game else None,
        draws=game.draws if tickets else [], tickets=tickets, history=page.history, next_before=page.next_before,
    )
