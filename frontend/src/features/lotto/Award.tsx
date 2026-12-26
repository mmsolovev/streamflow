import { useState } from 'react'
import { Crown } from 'lucide-react'
import { date, type State, type Prize, type Decision } from './model'

export function Award({
  winner,
  host,
  busy,
  grant,
}: {
  winner: State['history'][number]
  host: boolean
  busy: boolean
  grant: (prize: Prize | Decision) => void
}) {
  const [days, setDays] = useState('7')
  if (winner.vip_status === 'checking') return <span>Проверяем VIP…</span>
  if (winner.vip_status === 'pending') return <span>Выдаём VIP…</span>
  if (winner.vip_status === 'removing') return <span>Снимаем VIP…</span>
  if (winner.vip_status === 'manual') return <span>VIP под ручным управлением</span>
  if (winner.vip_status === 'expired') return <span>Срок VIP истёк</span>
  if (winner.vip_status === 'active' || winner.vip_status === 'review') {
    const review = winner.vip_status === 'review'
    const until = winner.vip_until ? date(winner.vip_until) : '—'
    const decide = (decision: Decision['decision']) => {
      const question =
        decision === 'manual'
          ? 'Отменить автоматическое снятие? Статус на Twitch не изменится.'
          : `Вы проверили на Twitch, что VIP призовой? Срок до ${until}. Если он прошёл, бот снимет VIP при ближайшей проверке.`
      if (window.confirm(`${winner.name}: ${question}`))
        grant({ ticket_id: winner.id, revision: winner.vip_revision, decision })
    }
    return (
      <div className="flex flex-wrap items-center gap-2">
        <span>
          {review ? 'VIP на сверке. Срок до' : 'VIP до'} {until}
        </span>
        {host && review && winner.vip_until && (
          <button disabled={busy} onClick={() => decide('confirm')}>
            Подтвердить приз
          </button>
        )}
        {host && (
          <button disabled={busy} onClick={() => decide('manual')}>
            Управлять вручную
          </button>
        )}
      </div>
    )
  }
  if (!host) return null
  return (
    <form
      className="flex flex-wrap items-center gap-2"
      onSubmit={(e) => {
        e.preventDefault()
        if (window.confirm(`Выдать VIP пользователю ${winner.name} на ${days} дн.?`))
          grant({ ticket_id: winner.id, days: Number(days) })
      }}
    >
      <label>
        <input
          type="number"
          min={1}
          max={365}
          required
          value={days}
          onChange={(e) => setDays(e.target.value)}
          className="w-18"
          aria-label="Срок VIP в днях"
        />{' '}
        дн.
      </label>
      <button disabled={busy}>
        <Crown size={16} />
        Выдать VIP
      </button>
    </form>
  )
}
