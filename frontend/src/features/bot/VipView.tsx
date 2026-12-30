import { UserName } from '@/components/entity/UserName'
import { useQuery } from '@tanstack/react-query'
import { Diamond, RefreshCw, Search, Settings2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { SectionHeader } from '@/components/layout/SectionHeader'
import { useAuth } from '@/features/auth/context'
import { useVipStealStatus } from './useVipSteal'
import { getVipRoster, type VipMember, type VipStealStatus } from './vipApi'
import { VipSettings } from './VipSettings'

const sources = {
  lotto: 'Лото',
  pool: 'Пул за баллы',
  external: 'Другие',
  review: 'На сверке',
}
const filters = { all: 'Все', bot: 'Выдал бот', ...sources }
const date = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' })
const timestamp = (value: string) => Date.parse(value + 'Z')

function remaining(value: string, now: number) {
  const minutes = Math.ceil((timestamp(value) - now) / 60000)
  if (minutes <= 0) return 'Срок истёк'
  const hours = Math.floor(minutes / 60)
  if (hours >= 24) return Math.floor(hours / 24) + ' д ' + (hours % 24) + ' ч'
  return hours ? hours + ' ч ' + (minutes % 60) + ' мин' : minutes + ' мин'
}

function theft(row: VipMember, vip?: VipStealStatus) {
  if (row.source === 'review') return 'На сверке'
  if (!row.position) return 'Защищён'
  if (!vip) return '—'
  if (!vip.enabled) return 'Выключено'
  if (!vip.token_connected) return 'Нет подключения'
  if (vip.mode === 'fill') return 'Набор в пул'
  return row.position === 1 ? 'Доступна кража' : 'В очереди'
}

function Member({
  row,
  vip,
  now,
}: {
  row: VipMember
  vip?: VipStealStatus
  now: number
}) {
  const status = theft(row, vip)
  return (
    <li className="vip-line grid border-t border-white/10 py-4 text-sm hover:bg-white/[0.025]">
      <div className="col-span-2 flex min-w-0 items-center gap-3 md:col-span-1">
        <span className="grid size-10 shrink-0 place-items-center rounded-full bg-pink-400/10 font-semibold text-pink-300">
          {row.name.slice(0, 2).toUpperCase()}
        </span>
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 font-semibold">
            <span className="truncate"><UserName twitchId={row.twitch_id}>{row.name}</UserName></span>
            <Diamond size={13} className="shrink-0 fill-pink-500 text-pink-200" />
          </div>
          <div className="truncate text-xs text-[var(--text-muted)]">@<UserName twitchId={row.twitch_id}>{row.login}</UserName></div>
        </div>
      </div>
      <div>
        <small>Источник</small>
        <span
          className={
            row.source === 'review'
              ? 'text-amber-300'
              : row.source === 'external'
                ? 'text-[var(--text-muted)]'
                : 'text-pink-300'
          }
        >
          {row.source === 'external' ? 'Неизвестен' : sources[row.source]}
        </span>
      </div>
      <div>
        <small>Выдача</small>
        {row.granted_at ? date.format(timestamp(row.granted_at)) : '—'}
        {row.source === 'lotto' && (
          <div className="text-xs text-[var(--text-muted)]">Время запроса</div>
        )}
      </div>
      <div>
        <small>Срок VIP</small>
        {row.expires_at ? (
          <>
            <div className="font-medium text-pink-200">
              {remaining(row.expires_at, now)}
            </div>
            <div className="text-xs text-[var(--text-muted)]">
              до {date.format(timestamp(row.expires_at))}
            </div>
          </>
        ) : row.position ? (
          'До кражи'
        ) : (
          '—'
        )}
      </div>
      <div>
        <small>Воровство</small>
        <span
          className={
            status === 'Доступна кража'
              ? 'font-semibold text-[var(--accent)]'
              : 'text-[var(--text-muted)]'
          }
        >
          {status}
        </span>
        {row.position && (
          <div className="text-xs text-[var(--text-muted)]">№ {row.position} в пуле</div>
        )}
      </div>
    </li>
  )
}

export function VipView() {
  const { isAdmin, user } = useAuth()
  const status = useVipStealStatus()
  const vip = status.data
  const [open, setOpen] = useState(false)
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('all')
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 15000)
    return () => window.clearInterval(timer)
  }, [])
  const roster = useQuery({
    queryKey: ['vip-steal', 'members'],
    queryFn: ({ signal }) => getVipRoster(signal),
    enabled: isAdmin && !!vip?.token_connected,
    staleTime: 30000,
    refetchInterval: 60000,
    retry: false,
  })
  const data = vip?.token_connected ? roster.data : undefined
  const rows = data?.members ?? []
  const stale = status.isError || roster.isError
  const counts: Record<string, number> = {
    all: rows.length,
    bot: 0,
    lotto: 0,
    pool: 0,
    review: 0,
    external: 0,
  }
  const bot = (row: VipMember) => row.source === 'pool' || row.source === 'lotto'
  for (const row of rows) {
    counts[row.source]++
    if (bot(row)) counts.bot++
  }
  const query = search.trim().toLowerCase().replace(/^@/, '')
  const visible = rows
    .filter(
      (row) =>
        (filter === 'all' || filter === row.source || (filter === 'bot' && bot(row))) &&
        [row.name, row.login, row.twitch_id].some((value) =>
          value.toLowerCase().includes(query),
        ),
    )
    .sort(
      (a, b) =>
        (a.position ?? Infinity) - (b.position ?? Infinity) ||
        (a.expires_at ?? 'Z').localeCompare(b.expires_at ?? 'Z') ||
        a.name.localeCompare(b.name),
    )
  const refresh = async () => {
    const result = await status.refetch()
    if (result.data?.token_connected) await roster.refetch()
    setNow(Date.now())
  }
  return (
    <div className="min-w-0 flex-1">
      <SectionHeader
        title="VIP канала"
        titleAdornment={<Diamond className="size-8 fill-pink-500 text-pink-200" />}
        subtitle={data && 'Список от ' + date.format(timestamp(data.checked_at))}
        action={
          <button
            onClick={() => setOpen(true)}
            disabled={!vip || !user?.can_write}
            className="inline-flex items-center gap-2 rounded-lg border border-pink-400/30 bg-pink-400/10 px-3 py-2 text-sm text-pink-200 hover:bg-pink-400/20"
          >
            <Settings2 size={16} /> Воровство випок
            {vip && (
              <span className="text-xs">
                {vip.enabled
                  ? vip.mode === 'steal'
                    ? '· Включено'
                    : '· Набор'
                  : '· Выкл.'}
              </span>
            )}
          </button>
        }
      >
        <button
          onClick={refresh}
          disabled={roster.isFetching || status.isFetching}
          aria-label="Обновить список VIP"
          className="rounded-lg border border-white/15 p-2 hover:text-pink-300"
        >
          <RefreshCw
            size={17}
            className={roster.isFetching || status.isFetching ? 'animate-spin' : ''}
          />
        </button>
      </SectionHeader>
      <div className="space-y-4 p-3 sm:p-6">
        {vip && !vip.token_connected && (
          <p>Для загрузки VIP подключите аккаунт стримера в окне «Воровство випок».</p>
        )}
        {(status.error || roster.error) && (
          <p role="alert" className="text-amber-300">
            {(status.error ?? roster.error)?.message}{' '}
            {data && 'Показан последний полученный список.'}
          </p>
        )}
        {(status.isLoading || roster.isLoading) && <p>Загружаем VIP…</p>}
        {data && (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(filters).map(([key, label]) => (
                  <button
                    key={key}
                    aria-pressed={filter === key}
                    onClick={() => setFilter(key)}
                    className="rounded-lg px-3 py-2 text-sm text-[var(--text-muted)] hover:bg-white/5 aria-pressed:bg-[var(--accent)] aria-pressed:text-black"
                  >
                    {label} <b className="ml-1 tabular-nums">{counts[key]}</b>
                  </button>
                ))}
              </div>
              <label className="flex w-full items-center gap-2 rounded-lg border border-white/15 bg-black/15 px-3 py-2 focus-within:border-pink-400 sm:w-60">
                <Search size={16} />
                <input
                  type="search"
                  aria-label="Поиск VIP"
                  placeholder="Имя, логин или ID"
                  className="min-w-0 flex-1 bg-transparent text-sm outline-none"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </label>
            </div>
            {!!data.missing && (
              <p className="text-sm text-amber-300">
                Twitch не подтвердил активные выдачи бота ({data.missing}). Они исключены
                из списка.
              </p>
            )}
            <div className="overflow-hidden rounded-xl border border-pink-200/10 bg-[var(--card-bg)]">
              <div className="vip-line hidden bg-pink-300/5 py-3 text-xs font-medium text-pink-200 md:grid">
                <span>Зритель</span>
                <span>Источник</span>
                <span>Выдача</span>
                <span>Срок VIP</span>
                <span>Воровство</span>
              </div>
              <ul>
                {visible.map((row) => (
                  <Member
                    key={row.twitch_id}
                    row={row}
                    vip={stale ? undefined : vip}
                    now={now}
                  />
                ))}
              </ul>
              {!visible.length && (
                <p className="p-10 text-center text-sm text-[var(--text-muted)]">
                  {rows.length
                    ? 'По этим условиям никто не найден'
                    : 'На канале пока нет VIP'}
                </p>
              )}
            </div>
            <p className="text-xs text-[var(--text-muted)]">
              В пуле {vip?.pool_active} из {vip?.pool_size}. Первым в очереди на кражу
              стоит тот, кто дольше всех в пуле.
            </p>
          </>
        )}
      </div>
      {open && vip && <VipSettings vip={vip} close={() => setOpen(false)} />}
    </div>
  )
}
