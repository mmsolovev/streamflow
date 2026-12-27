"""Single-channel lotto. Round row locks serialize registration, start and draws."""
from secrets import SystemRandom

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from database.models import LottoRound, LottoTicket
from utils.time_utils import utc_now_naive

rng = SystemRandom()
POOL = range(1, 100)
LINES = [range(start, start + 4) for start in range(5)]


class LottoConflict(Exception):
    pass


def winning_cells(numbers, drawn):
    return sorted({i for line in LINES if all(numbers[j] in drawn for j in line) for i in line})


def ticket_values(round_id, twitch_id, name):
    return dict(round_id=round_id, twitch_id=twitch_id, name=name,
                numbers=rng.sample(POOL, 8), won=False)


async def register(session, twitch_id, name):
    game = await session.scalar(
        select(LottoRound).where(LottoRound.status == "open").with_for_update(read=True)
    )
    if game is None:
        return
    await session.execute(
        insert(LottoTicket).values(**ticket_values(game.id, twitch_id, name))
        .on_conflict_do_nothing(constraint="uq_lotto_player")
    )
    await session.commit()


async def advance(session, action, round_id, turn):
    if action == "open":
        new_id = await session.scalar(
            insert(LottoRound).values(status="open", draws=[], opened_at=utc_now_naive())
            .on_conflict_do_nothing().returning(LottoRound.id)
        )
        if new_id is None:
            raise LottoConflict("Раунд уже открыт.")
        await session.commit()
        return []

    game = await session.scalar(
        select(LottoRound).where(LottoRound.id == round_id).with_for_update()
    )
    if not game or game.status not in ("open", "playing") or turn != len(game.draws):
        raise LottoConflict("Раунд изменился. Проверьте текущий ход.")

    winners = []
    players = select(LottoTicket.id).where(LottoTicket.round_id == game.id)
    if action == "cancel":
        game.status = "cancelled"
        game.finished_at = utc_now_naive()
    elif action == "start" and game.status == "open":
        if await session.scalar(players.limit(1)) is None:
            raise LottoConflict("Дождитесь хотя бы одного участника.")
        game.status = "playing"
    elif action == "draw" and game.status == "playing":
        drawn = set(game.draws)
        number = rng.choice([n for n in POOL if n not in drawn])
        game.draws = [*game.draws, number]
        drawn.add(number)
        # The first three draws cannot complete a line. After that only tickets
        # containing the new number can win. IDs preserve registration order.
        if len(drawn) >= 4:
            candidates = (
                select(LottoTicket)
                .where(LottoTicket.round_id == game.id, LottoTicket.numbers.contains([number]))
                .order_by(LottoTicket.id)
            )
            for ticket in await session.scalars(candidates):
                if winning_cells(ticket.numbers, drawn):
                    ticket.won = True
                    winners.append(ticket.name)
                    break
        if winners:
            game.status = "finished"
            game.finished_at = utc_now_naive()
    else:
        raise LottoConflict("Действие недоступно на этом этапе.")
    await session.commit()
    return winners
