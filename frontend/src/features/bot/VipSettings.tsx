import { Save, X } from 'lucide-react'
import { useState } from 'react'

import { Modal } from '@/components/ui/Modal'
import { FlagToggle } from '@/components/ui/FlagToggle'
import { goToStreamerLogin } from '@/features/auth/api'
import { useStreamerStatus } from '@/features/auth/useStreamerStatus'
import {
  useUpdateVipStealSettings,
  useUpdateVipStealStatus,
} from '@/features/bot/useVipSteal'
import type { VipStealStatus } from '@/features/bot/vipApi'

function VipSettingsForm({
  status,
  update,
  busy,
}: {
  status: VipStealStatus
  update: ReturnType<typeof useUpdateVipStealSettings>
  busy: boolean
}) {
  const [poolSize, setPoolSize] = useState(status.pool_size)
  const [baseCost, setBaseCost] = useState(status.base_reward_cost)
  const [cost20, setCost20] = useState(status.steal_costs['20'])
  const [cost40, setCost40] = useState(status.steal_costs['40'])
  const [cost60, setCost60] = useState(status.steal_costs['60'])
  const [cost80, setCost80] = useState(status.steal_costs['80'])
  const [timeout20, setTimeout20] = useState(status.timeouts['20'])
  const [timeout40, setTimeout40] = useState(status.timeouts['40'])
  const [timeout60, setTimeout60] = useState(status.timeouts['60'])
  const [timeout80, setTimeout80] = useState(status.timeouts['80'])

  const numberField = (
    label: string,
    value: number,
    onChange: (value: number) => void,
    max = 1_000_000_000,
  ) => (
    <label className="flex min-w-0 flex-col gap-1 text-xs text-[var(--text-muted)]">
      <span>{label}</span>
      <input
        required
        type="number"
        min={1}
        max={max}
        value={value}
        onChange={(event) => onChange(Number(event.target.value))}
        className="w-full rounded-md border border-white/15 bg-black/20 px-2.5 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
      />
    </label>
  )

  return (
    <form
      className="mt-5 rounded-md border border-white/10 p-4"
      onSubmit={(event) => {
        event.preventDefault()
        update.mutate({
          pool_size: poolSize,
          base_reward_cost: baseCost,
          steal_20_cost: cost20,
          steal_40_cost: cost40,
          steal_60_cost: cost60,
          steal_80_cost: cost80,
          timeout_20_seconds: timeout20,
          timeout_40_seconds: timeout40,
          timeout_60_seconds: timeout60,
          timeout_80_seconds: timeout80,
        })
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {numberField('Размер пула VIP', poolSize, setPoolSize, 1000)}
        {numberField('Получить VIP — баллы', baseCost, setBaseCost)}
        {numberField('Шанс 20% — баллы', cost20, setCost20)}
        {numberField('Шанс 40% — баллы', cost40, setCost40)}
        {numberField('Шанс 60% — баллы', cost60, setCost60)}
        {numberField('Шанс 80% — баллы', cost80, setCost80)}
      </div>
      <h3 className="mt-5 mb-3 text-sm font-medium text-[var(--text)]">
        Таймаут при неудаче, секунд
      </h3>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {numberField('Шанс 20%', timeout20, setTimeout20, 1_209_600)}
        {numberField('Шанс 40%', timeout40, setTimeout40, 1_209_600)}
        {numberField('Шанс 60%', timeout60, setTimeout60, 1_209_600)}
        {numberField('Шанс 80%', timeout80, setTimeout80, 1_209_600)}
      </div>
      <button
        type="submit"
        disabled={busy || (status.enabled && !status.token_connected)}
        className="mt-5 inline-flex items-center gap-2 rounded-md bg-[var(--accent)] px-3 py-2 text-sm font-medium text-black hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
      >
        <Save className="h-4 w-4" />
        {update.isPending ? 'Сохранение…' : 'Сохранить настройки'}
      </button>
      {status.enabled && !status.token_connected ? (
        <p className="mt-2 text-xs text-amber-300">
          Для сохранения активных наград сначала подключите streamer-токен.
        </p>
      ) : null}
    </form>
  )
}

export function VipSettings({ vip, close }: { vip: VipStealStatus; close: () => void }) {
  const update = useUpdateVipStealStatus()
  const settings = useUpdateVipStealSettings()
  const busy = settings.isPending || update.isPending
  const streamer = useStreamerStatus()
  return (
    <Modal
      labelledBy="vip-title"
      onClose={close}
      busy={busy}
      className="w-full max-w-3xl rounded-xl border border-pink-300/20 bg-[var(--section-bg)] p-5 text-sm shadow-2xl"
    >
      <div className="flex items-center justify-between gap-3">
        <h2 id="vip-title" className="text-lg font-semibold text-[var(--accent)]">
          Воровство випок
        </h2>
        <button aria-label="Закрыть" disabled={busy} onClick={close}>
          <X />
        </button>
      </div>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg bg-[var(--card-bg)] p-4">
        <span>
          Пул VIP · {vip.pool_active} из {vip.pool_size}
        </span>
        <div className="flex items-center gap-2">
          {vip.enabled ? 'Включено' : 'Выключено'}
          <FlagToggle
            value={vip.enabled}
            label="Включить или выключить воровство випок"
            variant="switch"
            onChange={(next) => update.mutate(next)}
            disabled={!vip.enabled && !vip.token_connected}
            busy={busy}
          />
        </div>
      </div>
      <p className="mt-4 leading-relaxed text-[var(--text-muted)]">
        Зрители покупают VIP за баллы канала. Когда пул заполнится, можно попытаться
        забрать самый старый VIP из пула. При неудаче зритель получит таймаут. Призы лото
        и ручные выдачи защищены.
      </p>
      {!vip.token_connected && (
        <div className="mt-4">
          <button onClick={goToStreamerLogin} className="text-[var(--accent)] underline">
            Подключить аккаунт стримера
          </button>
          <p className="mt-2 break-words text-xs">
            {streamer.data?.requested_scopes?.join(', ')}
          </p>
        </div>
      )}
      <VipSettingsForm
        status={vip}
        update={settings}
        busy={busy}
        key={JSON.stringify([
          vip.pool_size,
          vip.base_reward_cost,
          vip.steal_costs,
          vip.timeouts,
        ])}
      />
    </Modal>
  )
}
