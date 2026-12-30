import { UserName } from '@/components/entity/UserName'
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '@/api/client'

type Snapshot = {
  players: { id: string; name: string; vip: boolean; source: string | null }[]
  events: string[]
}
const actions = {
  add: 'Выдать вручную',
  remove: 'Снять вручную',
  buy: 'Купить VIP',
  win: 'Кража · победа',
  lose: 'Кража · проигрыш',
  expire: 'Завершить срок приза',
  uncertain: 'Покупка с потерей ответа',
}
const sources: Record<string, string> = {
  lotto: 'Лото',
  pool: 'Пул за баллы',
  pool_attempt: 'Покупка или кража на проверке',
  pool_swap: 'Передача на проверке',
  conflict: 'Конфликт источников',
}
const path = '/lotto/vip'
const baseURL = '/api/sandbox'

export function DemoVip() {
  const [open, setOpen] = useState(false)
  const [selected, setSelected] = useState('')
  const client = useQueryClient()
  const state = useQuery({
    queryKey: ['lotto', 'virtual-vip'],
    queryFn: async ({ signal }) => (await api.get<Snapshot>(path, { baseURL, signal })).data,
    enabled: open,
    refetchInterval: 5000,
  })
  const players = state.data?.players ?? []
  const player = players.find((row) => row.id === selected) ?? players[0]
  const change = useMutation({
    mutationFn: (action: string) => api.post(path, { user: player.id, action }, { baseURL }),
    onSettled: () => client.invalidateQueries({ queryKey: ['lotto'] }),
  })

  return (
    <details className="w-full" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="cursor-pointer font-semibold text-amber-200">Виртуальный Twitch · VIP</summary>
      {player && (
        <div className="mt-3 grid gap-3">
          <label>
            Зритель{' '}
            <select
              className="max-w-full"
              value={player.id}
              onChange={(e) => setSelected(e.target.value)}
            >
              {players.map((row) => (
                <option key={row.id} value={row.id}>
                  {row.name} · {row.id}{row.vip ? ' · VIP' : ''}
                </option>
              ))}
            </select>
          </label>
          <p>
            <UserName twitchId={player.id}>{player.name}</UserName> · {player.vip ? 'VIP есть' : 'VIP нет'} ·{' '}
            {player.source ? sources[player.source] ?? player.source : 'Без автоматического управления'}
          </p>
          <div className="flex flex-wrap gap-2">
            {Object.entries(actions).map(([key, label]) => (
              <button
                key={key}
                disabled={change.isPending || (key === 'expire' && player.source !== 'lotto')}
                onClick={() => change.mutate(key)}
              >
                {label}
              </button>
            ))}
          </div>
          <p>Для кражи сначала купите VIP другим зрителем. Штрафы и баллы видны только в журнале.</p>
          <ol aria-live="polite" className="text-xs text-violet-100">
            {state.data?.events.map((event, i) => <li key={i}>{event}</li>)}
          </ol>
        </div>
      )}
      {(change.error || state.error) && <p role="alert">{(change.error ?? state.error)?.message}</p>}
    </details>
  )
}
