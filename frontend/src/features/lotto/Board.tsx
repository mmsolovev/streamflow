import { UserName } from '@/components/entity/UserName'
import { useState } from 'react'
import { Crown, History, Tickets, Trophy } from 'lucide-react'
import { useAuth } from '@/features/auth/context'
import { Award } from './Award'
import { DemoControls } from './DemoControls'
import { date, sandbox, type Action, type Decision, type Prize, type State } from './model'
import { useLottoHistory, useLottoUpdate } from './useLottoState'

const labels: Record<string, string> = {
  idle: 'Игра выключена',
  open: 'Идёт регистрация',
  playing: 'Игра идёт',
  finished: 'Раунд завершён',
  cancelled: 'Раунд отменён',
}

export function Board({ game }: { game: State }) {
  const { user } = useAuth()
  const host = Boolean(user?.can_write && user.capabilities?.includes('host_lotto'))
  const [search, setSearch] = useState('')
  const [cursors, setCursors] = useState<number[]>([])
  const before = cursors.at(-1)
  const older = useLottoHistory(before)
  const page = before === undefined ? game : older.data
  const next = page?.next_before
  const { status, tickets, draws, history } = game
  const drawn = new Set(draws)
  const latest = draws.at(-1)
  const open = status === 'open'
  const playing = status === 'playing'
  const winner = history.find((row) => row.round_id === game.round_id)
  const update = useLottoUpdate(game.round_id)
  const act = (action: Action['action']) =>
    update.mutate({ action, round_id: game.round_id, turn: draws.length })
  const awardProps = {
    host,
    busy: update.isPending,
    grant: (body: Prize | Decision) => update.mutate(body),
  }
  const visible = tickets
    .filter((t) => t.won || t.name.toLowerCase().includes(search.trim().toLowerCase()))
    .sort((a, b) => Number(b.won) - Number(a.won))
  return (
    <>
      <section className="lot-stage">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-3 text-xs font-semibold uppercase tracking-widest text-violet-200">
            {game.round_id && <span>Раунд №{game.round_id}</span>}
            {labels[status]}
          </div>
          <h1 className="my-3 text-5xl font-black tracking-tight sm:text-6xl">Лото</h1>
          <p className="max-w-xl text-sm leading-relaxed text-violet-100">
            {open ? (
              <>
                Напишите <b>!лото</b> в {sandbox ? 'локальном чате' : 'чате Twitch'},
                чтобы получить билет.{' '}
              </>
            ) : playing ? (
              'Регистрация закрыта. '
            ) : !winner ? (
              'Дождитесь регистрации и напишите !лото в чате Twitch. '
            ) : null}
            Соберите четыре соседних числа из восьми. При ничьей побеждает тот, кто
            зарегистрировался раньше.
          </p>
          {host && (
            <div className="mt-5 flex flex-wrap gap-3">
              <button
                className="lot-main"
                disabled={update.isPending || (open && !tickets.length)}
                onClick={() => act(open ? 'start' : playing ? 'draw' : 'open')}
              >
                {open ? 'Начать' : playing ? 'Следующее число' : 'Открыть регистрацию'}
              </button>
              {(open || playing) && (
                <button
                  disabled={update.isPending}
                  onClick={() => {
                    if (window.confirm('Отменить раунд без победителя?')) act('cancel')
                  }}
                >
                  Отменить раунд
                </button>
              )}
            </div>
          )}
        </div>
        <div className="grid shrink-0 justify-items-center gap-3" aria-live="polite">
          <div className="lot-ball" key={latest}>
            {latest ?? '?'}
          </div>
          <span className="text-sm font-semibold text-violet-200">
            {latest ? 'Ход ' + draws.length + ' из 99' : 'Числа от 1 до 99'}
          </span>
        </div>
      </section>
      {sandbox && host && (
        <DemoControls
          game={game}
          busy={update.isPending}
          failed={update.isError}
          draw={() => act('draw')}
          fill={(count) => update.mutate({ count })}
        />
      )}
      {update.isError && (
        <p role="alert" className="sticky top-16 z-10 rounded-xl bg-rose-950 p-3">
          {update.error.message}
        </p>
      )}
      {winner && (
        <section
          role="status"
          className="lot-winner flex flex-wrap items-center justify-between gap-3"
        >
          <h2>
            <Trophy />
            Победитель — <UserName ticket={winner.id}>{winner.name}</UserName>
          </h2>
          <Award key={winner.id} winner={winner} {...awardProps} />
        </section>
      )}
      {!!draws.length && (
        <section className="lot-panel">
          <h2>Выпавшие числа</h2>
          <ol className="mt-3 flex flex-wrap gap-2">
            {draws.map((n) => (
              <li className="lot-chip" key={n}>
                {n}
              </li>
            ))}
          </ol>
        </section>
      )}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2>
          <Tickets />
          Участники · {tickets.length}
        </h2>
        {!!tickets.length && (
          <input
            type="search"
            placeholder="Найти свой билет"
            aria-label="Поиск по нику"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        )}
      </div>
      {visible.length ? (
        <div className="lot-grid">
          {visible.map((ticket) => (
            <article
              key={ticket.id}
              className={'lot-ticket ' + (ticket.won ? 'lot-gold' : '')}
            >
              <div className="mb-3 flex items-center justify-between gap-2">
                <strong className="truncate"><UserName ticket={ticket.id}>{ticket.name}</UserName></strong>
                {ticket.won ? (
                  <Crown size={20} />
                ) : (
                  <span className="text-xs text-violet-200">
                    {ticket.numbers.filter((n) => drawn.has(n)).length} / 8
                  </span>
                )}
              </div>
              <ol className="grid grid-cols-8 gap-1">
                {ticket.numbers.map((n, i) => (
                  <li
                    key={n}
                    className={
                      ticket.winning_cells.includes(i)
                        ? 'lot-line'
                        : drawn.has(n)
                          ? 'lot-hit'
                          : ''
                    }
                    aria-label={drawn.has(n) ? n + ' отмечено' : String(n)}
                  >
                    {n}
                  </li>
                ))}
              </ol>
            </article>
          ))}
        </div>
      ) : (
        <p className="lot-panel text-center text-violet-200">
          {tickets.length
            ? 'Билет не найден'
            : open
              ? 'Ждём первую команду !лото'
              : 'Билеты появятся здесь после регистрации'}
        </p>
      )}
      <section className="lot-panel">
        <h2>
          <History />
          История победителей
        </h2>
        {before !== undefined && older.isLoading && <p>Загрузка истории…</p>}
        {older.isError && <p role="alert">Не удалось загрузить историю.</p>}
        {page && !page.history.length && (
          <p className="mt-3 text-sm text-violet-200">
            Здесь появятся победители завершённых раундов.
          </p>
        )}
        {page?.history.map((row) => (
          <div
            key={row.id}
            className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-white/10 pt-3 text-sm"
          >
            <div>
              <strong><UserName ticket={row.id}>{row.name}</UserName></strong>
              <div className="text-xs text-violet-200">
                №{row.round_id} · {date(row.finished_at)}
              </div>
            </div>
            {row.id !== winner?.id && <Award winner={row} {...awardProps} />}
          </div>
        ))}
        {(before !== undefined || next != null) && (
          <nav className="mt-3 flex gap-3" aria-label="Страницы истории">
            <button
              disabled={!cursors.length}
              onClick={() => setCursors(cursors.slice(0, -1))}
            >
              Новее
            </button>
            <button
              disabled={next == null}
              onClick={() => next != null && setCursors([...cursors, next])}
            >
              Старее
            </button>
          </nav>
        )}
      </section>
    </>
  )
}
