import { KeyRound, Link2, Save, SmilePlus, ToggleRight } from 'lucide-react'
import { useState } from 'react'

import { SectionHeader } from '@/components/layout/SectionHeader'
import { FlagToggle } from '@/components/ui/FlagToggle'
import { StatChip } from '@/components/ui/StatChip'
import { goToStreamerLogin } from '@/features/auth/api'
import {
  useSevenTvStatus,
  useUpdateSevenTvSettings,
  useUpdateSevenTvStatus,
} from '@/features/bot/useSevenTv'
import type { SevenTvStatus } from '@/features/bot/seventvApi'

function SettingsForm({ status }: { status: SevenTvStatus }) {
  const update = useUpdateSevenTvSettings()
  const [setId, setSetId] = useState(status.emote_set_id ?? '')
  const [poolSize, setPoolSize] = useState(status.pool_size)
  const [rewardCost, setRewardCost] = useState(status.reward_cost)

  return (
    <form
      className="mt-5 rounded-md border border-white/10 p-4"
      onSubmit={(event) => {
        event.preventDefault()
        update.mutate({ emote_set_id: setId.trim() || null, pool_size: poolSize, reward_cost: rewardCost })
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <label className="flex min-w-0 flex-col gap-1 text-xs text-[var(--text-muted)] sm:col-span-2 lg:col-span-3">
          <span>ID набора смайликов 7TV</span>
          <input
            value={setId}
            onChange={(event) => setSetId(event.target.value)}
            placeholder="например, 61e4710877175547b4258856"
            className="w-full rounded-md border border-white/15 bg-black/20 px-2.5 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
          />
          <span className="mt-1 text-xs text-[var(--text-muted)]">
            Это ID набора из адреса страницы 7TV, например /emote-sets/&lt;ID&gt;.
          </span>
        </label>
        <label className="flex min-w-0 flex-col gap-1 text-xs text-[var(--text-muted)]">
          <span>Размер пула смайликов</span>
          <input
            type="number"
            min={1}
            max={1000}
            value={poolSize}
            onChange={(event) => setPoolSize(Number(event.target.value))}
            className="w-full rounded-md border border-white/15 bg-black/20 px-2.5 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
          />
        </label>
        <label className="flex min-w-0 flex-col gap-1 text-xs text-[var(--text-muted)]">
          <span>Стоимость награды, баллы</span>
          <input
            type="number"
            min={1}
            max={1_000_000_000}
            value={rewardCost}
            onChange={(event) => setRewardCost(Number(event.target.value))}
            className="w-full rounded-md border border-white/15 bg-black/20 px-2.5 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
          />
        </label>
      </div>
      <button
        type="submit"
        disabled={update.isPending || (status.enabled && (!status.seventv_token_connected || !status.streamer_token_connected))}
        className="mt-5 inline-flex items-center gap-2 rounded-md bg-[var(--accent)] px-3 py-2 text-sm font-medium text-black hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
      >
        <Save className="h-4 w-4" />
        {update.isPending ? 'Сохранение…' : 'Сохранить настройки'}
      </button>
    </form>
  )
}

export function SevenTvView() {
  const status = useSevenTvStatus()
  const update = useUpdateSevenTvStatus()
  const seven = status.data
  const canEnable = Boolean(seven?.seventv_token_connected && seven?.streamer_token_connected && seven?.emote_set_id)

  return (
    <div className="flex flex-1 flex-col">
      <SectionHeader
        title="7TV"
        subtitle="Смайлики за баллы канала"
        stats={
          seven ? (
            <>
              <StatChip label="Пул" value={`${seven.pool_active}/${seven.pool_size}`} />
              <StatChip label="Награда" value={`${seven.reward_cost} баллов`} />
            </>
          ) : undefined
        }
        action={
          seven ? (
            <div className="flex items-center gap-2 rounded-md border border-white/10 px-3 py-1.5 text-sm text-[var(--text)]">
              <ToggleRight className="h-4 w-4 text-[var(--accent)]" />
              <span>{seven.enabled ? 'Включена' : 'Выключена'}</span>
              <FlagToggle
                value={seven.enabled}
                label="Включить или выключить механику 7TV"
                variant="switch"
                onChange={(next) => update.mutate(next)}
                disabled={!canEnable}
                busy={update.isPending}
              />
            </div>
          ) : undefined
        }
      >
        <span className="text-xs text-[var(--text-muted)]">Доступно только администраторам</span>
      </SectionHeader>

      <div className="flex flex-1 p-6">
        <div className="w-full max-w-3xl rounded-lg border border-white/10 bg-white/[0.03] p-5 text-sm">
          <div className="flex items-start gap-3">
            <SmilePlus className="mt-0.5 h-5 w-5 shrink-0 text-[var(--accent)]" />
            <div>
              <h2 className="font-social text-[var(--text)]">Пул 7TV-смайликов</h2>
              <p className="mt-2 leading-relaxed text-[var(--text-muted)]">
                Пользователь вставляет ссылку на смайлик в награду Twitch. Если пул заполнен,
                новый смайлик заменяет самый старый добавленный этой механикой. Смайлики,
                добавленные вручную в 7TV, сервис не удаляет.
              </p>
            </div>
          </div>

          {seven ? (
            <div className="mt-5 grid gap-3 sm:grid-cols-2">
              <div className="rounded-md border border-white/10 p-4">
                <div className="flex items-center gap-2 text-[var(--text)]">
                  <KeyRound className="h-4 w-4 text-[var(--accent)]" />
                  <span className="font-medium">Авторизация 7TV</span>
                </div>
                <p className="mt-2 text-[var(--text-muted)]">
                  {seven.seventv_token_connected
                    ? 'SEVENTV_TOKEN найден. Используется отдельный JWT аккаунта mishgan_sol.'
                    : 'Добавьте JWT аккаунта mishgan_sol в SEVENTV_TOKEN в .env и перезапустите бота.'}
                </p>
                <p className="mt-2 text-xs text-[var(--text-muted)]">
                  JWT можно получить после входа в 7TV из данных сессии сайта. Twitch-токен для этого не подходит.
                </p>
              </div>
              <div className="rounded-md border border-white/10 p-4">
                <div className="flex items-center gap-2 text-[var(--text)]">
                  <Link2 className="h-4 w-4 text-[var(--accent)]" />
                  <span className="font-medium">Награды Twitch</span>
                </div>
                <p className="mt-2 text-[var(--text-muted)]">
                  {seven.streamer_token_connected
                    ? 'Streamer-токен Twitch подключён.'
                    : 'Нужен streamer-токен Twitch для чтения и возврата баллов Channel Points.'}
                </p>
                {!seven.streamer_token_connected ? (
                  <button
                    type="button"
                    onClick={goToStreamerLogin}
                    className="mt-3 rounded-md bg-[var(--accent)] px-3 py-1.5 text-sm font-medium text-black hover:opacity-90"
                  >
                    Подключить streamer-токен
                  </button>
                ) : null}
              </div>
            </div>
          ) : null}

          {seven ? <SettingsForm status={seven} /> : null}
          {seven && !canEnable ? (
            <p className="mt-3 text-xs text-amber-300">
              Для включения нужны SEVENTV_TOKEN, streamer-токен Twitch и ID набора 7TV.
            </p>
          ) : null}
        </div>
      </div>
    </div>
  )
}
