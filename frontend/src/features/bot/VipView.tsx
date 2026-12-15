import { KeyRound, Save, ShieldCheck, ToggleRight } from 'lucide-react'
import { useState } from 'react'

import { SectionHeader } from '@/components/layout/SectionHeader'
import { FlagToggle } from '@/components/ui/FlagToggle'
import { StatChip } from '@/components/ui/StatChip'
import { goToStreamerLogin } from '@/features/auth/api'
import { useStreamerStatus } from '@/features/auth/useStreamerStatus'
import {
  useUpdateVipStealSettings,
  useUpdateVipStealStatus,
  useVipStealStatus,
} from '@/features/bot/useVipSteal'
import type { VipStealStatus } from '@/features/bot/vipApi'

function VipSettingsForm({ status }: { status: VipStealStatus }) {
  const update = useUpdateVipStealSettings()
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
      <h3 className="mt-5 mb-3 text-sm font-medium text-[var(--text)]">Таймаут при неудаче, секунд</h3>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {numberField('Шанс 20%', timeout20, setTimeout20, 1_209_600)}
        {numberField('Шанс 40%', timeout40, setTimeout40, 1_209_600)}
        {numberField('Шанс 60%', timeout60, setTimeout60, 1_209_600)}
        {numberField('Шанс 80%', timeout80, setTimeout80, 1_209_600)}
      </div>
      <button
        type="submit"
        disabled={update.isPending || (status.enabled && !status.token_connected)}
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

export function VipView() {
  const status = useVipStealStatus()
  const streamer = useStreamerStatus()
  const update = useUpdateVipStealStatus()
  const vip = status.data
  const tokenConnected = vip?.token_connected ?? false

  return (
    <div className="flex flex-1 flex-col">
      <SectionHeader
        title="VIP"
        subtitle="Воровство випок"
        stats={
          vip ? (
            <>
              <StatChip label="Пул" value={`${vip.pool_active}/${vip.pool_size}`} />
              <StatChip label="Режим" value={vip.mode === 'steal' ? 'Кража' : 'Набор'} />
            </>
          ) : undefined
        }
        action={
          vip ? (
            <div className="flex items-center gap-2 rounded-md border border-white/10 px-3 py-1.5 text-sm text-[var(--text)]">
              <ToggleRight className="h-4 w-4 text-[var(--accent)]" />
              <span>{vip.enabled ? 'Включена' : 'Выключена'}</span>
              <FlagToggle
                value={vip.enabled}
                label="Включить или выключить механику VIP"
                variant="switch"
                onChange={(next) => update.mutate(next)}
                disabled={!tokenConnected}
                busy={update.isPending}
              />
            </div>
          ) : undefined
        }
      >
        <span className="text-xs text-[var(--text-muted)]">Настройки наград задаются через .env</span>
      </SectionHeader>

      <div className="flex flex-1 p-6">
        <div className="w-full max-w-3xl rounded-lg border border-white/10 bg-white/[0.03] p-5 text-sm">
          <div className="flex items-start gap-3">
            <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-[var(--accent)]" />
            <div>
              <h2 className="font-social text-[var(--text)]">Пул VIP-статусов</h2>
              <p className="mt-2 leading-relaxed text-[var(--text-muted)]">
                В пул попадают только пользователи, получившие VIP через эту механику.
                Обычные VIP канала не затрагиваются. При переполнении пула появляются
                четыре награды для попытки украсть самый старый статус.
              </p>
            </div>
          </div>

          <div className="mt-5 rounded-md border border-white/10 p-4">
            <div className="flex items-center gap-2 text-[var(--text)]">
              <KeyRound className="h-4 w-4 text-[var(--accent)]" />
              <span className="font-medium">Streamer-токен Twitch</span>
            </div>
            <p className="mt-2 text-[var(--text-muted)]">
              {tokenConnected
                ? 'Подключён. Токен хранится отдельно от обычной авторизации бота.'
                : 'Не подключён. Для управления наградами, VIP и таймаутами нужен отдельный токен аккаунта канала.'}
            </p>
            {!tokenConnected ? (
              <button
                type="button"
                onClick={goToStreamerLogin}
                className="mt-3 rounded-md bg-[var(--accent)] px-3 py-1.5 text-sm font-medium text-black hover:opacity-90"
              >
                Подключить streamer-токен
              </button>
            ) : null}
            {streamer.data?.requested_scopes?.length ? (
              <p className="mt-3 text-xs text-[var(--text-muted)]">
                Запрашиваемые права: {streamer.data.requested_scopes.join(', ')}
              </p>
            ) : null}
          </div>

          {vip ? (
            <VipSettingsForm
              key={`${vip.pool_size}-${vip.base_reward_cost}-${vip.steal_costs['20']}-${vip.steal_costs['40']}-${vip.steal_costs['60']}-${vip.steal_costs['80']}-${vip.timeouts['20']}-${vip.timeouts['40']}-${vip.timeouts['60']}-${vip.timeouts['80']}`}
              status={vip}
            />
          ) : null}
        </div>
      </div>
    </div>
  )
}
