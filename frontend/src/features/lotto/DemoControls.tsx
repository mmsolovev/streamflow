import { useEffect, useState } from 'react'
import { DemoVip } from './DemoVip'
import type { State } from './model'

export function DemoControls({
  game,
  busy,
  failed,
  draw,
  fill,
}: {
  game: State
  busy: boolean
  failed: boolean
  draw: () => void
  fill: (count: number) => void
}) {
  const [count, setCount] = useState('20')
  const [auto, setAuto] = useState(false)
  const remaining = Math.max(0, 500 - game.tickets.length)
  useEffect(() => {
    if (!auto || busy || failed || game.status !== 'playing') return
    const id = window.setTimeout(draw, 650)
    return () => window.clearTimeout(id)
  }, [auto, busy, failed, game.status, draw])

  return (
    <aside className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-300/40 bg-amber-300/5 p-4 text-sm">
      <div>
        <strong className="text-amber-200">Sandbox · Тестовое лото</strong>
        <p className="mt-1 text-violet-100">
          {game.status === 'open'
            ? 'Добавьте случайных участников или отправьте !лото в локальный чат.'
            : game.status === 'playing'
              ? 'Автокрутка остановится при победе.'
              : 'Откройте регистрацию, чтобы добавить случайных участников.'}{' '}
          VIP действует только на стенде.
        </p>
      </div>
      {game.status === 'open' &&
        (remaining ? (
          <form
            className="flex flex-wrap items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault()
              fill(Number(count))
            }}
          >
            <label>
              Участников{' '}
              <input
                type="number"
                required
                min="1"
                max={remaining}
                aria-label="Сколько участников добавить"
                value={count}
                onChange={(e) => setCount(e.target.value)}
                className="w-24"
              />
            </label>
            <button disabled={busy}>Добавить случайных</button>
            <span className="text-xs">Ещё до {remaining}</span>
          </form>
        ) : (
          <span>Все 500 мест заняты</span>
        ))}
      {game.status === 'playing' && (
        <button onClick={() => setAuto(!auto)}>
          {auto ? 'Остановить автокрутку' : 'Автокрутка'}
        </button>
      )}
      <DemoVip />
    </aside>
  )
}
