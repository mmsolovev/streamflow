import { useEffect, useMemo, useRef, useState } from 'react'
import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Coins,
  Copy,
  ExternalLink,
  RefreshCw,
  Search,
} from 'lucide-react'
import { toast } from 'sonner'
import { SectionHeader } from '@/components/layout/SectionHeader'
import { useDebouncedValue } from '@/hooks/useDebouncedValue'
import { useAuth } from '@/features/auth/context'
import { useSevenTvStatus } from './useSevenTv'
import { SevenTvRewards } from './SevenTvRewards'
import {
  analogue,
  compareSets,
  labels,
  parseSetId,
  readChoices,
  readPopularity,
  readHistory,
  type Period,
  readSet,
  searchTag,
  themeIndex,
  type Emote,
  type Collection,
} from './seventvCatalog'

const button =
  'inline-flex items-center justify-center gap-2 rounded-lg border border-white/15 px-3 py-2 text-sm hover:bg-white/10 disabled:opacity-40'
const primary = button + ' bg-white text-black font-medium hover:bg-[#e0e0e0]!'
const chip =
  button +
  ' aria-pressed:bg-[#383838] aria-pressed:text-white aria-pressed:border-[var(--accent)]'
const field =
  'min-w-0 rounded-lg border border-white/15 bg-black/20 px-3 py-2 text-sm focus:border-[var(--accent)]'
const base = 'https://7tv.app/'
const demo = import.meta.env.MODE === 'sandbox'
const tabs = {
  active: 'Активный набор',
  compare: 'Сравнение',
  theme: 'По тегу',
  history: 'История',
}
const keyOf = (item: Emote) => item.id + ':' + item.alias

function CopyName({ name, bulk = false }: { name: string; bulk?: boolean }) {
  return (
    <button
      type="button"
      disabled={!name}
      className={
        bulk ? button : 'rounded p-1 text-[var(--text-muted)] hover:text-[var(--accent)]'
      }
      title={bulk ? 'Скопировать имена из выборки' : 'Скопировать ' + name}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(name)
          toast.success(bulk ? 'Список скопирован' : name + ' скопировано')
        } catch {
          toast.error('Браузер заблокировал копирование')
        }
      }}
    >
      <Copy size={15} />
      {bulk && 'Копировать список'}
    </button>
  )
}

function Tile({
  item,
  mentions,
  compact = false,
  match,
  inSet,
  onFind,
}: {
  item: Emote
  mentions?: number
  compact?: boolean
  match?: string
  inSet?: boolean
  onFind?: () => void
}) {
  const preview = item.preview ? (
    <span className={compact ? 'text-3xl' : 'text-5xl'}>{item.preview}</span>
  ) : (
    <img
      alt=""
      loading="lazy"
      className={compact ? 'size-11 object-contain' : 'h-16 w-full object-contain'}
      src={'https://cdn.7tv.app/emote/' + item.id + '/2x.webp'}
    />
  )
  return (
    <div
      className={
        compact
          ? 'flex min-w-0 flex-col items-center gap-2 sm:flex-row sm:flex-wrap'
          : 'flex min-w-0 flex-col items-center gap-2 rounded-xl border border-white/5 bg-[var(--card-bg)] p-3 hover:border-[var(--accent)]'
      }
    >
      <a
        className={compact ? 'shrink-0' : 'grid w-full place-items-center h-20'}
        href={demo ? undefined : base + 'emotes/' + item.id}
        target="_blank"
        rel="noreferrer"
        title={item.defaultName + ' · 7TV'}
      >
        {preview}
      </a>
      <div className="flex min-w-0 max-w-full items-center gap-1">
        <a
          href={demo ? undefined : base + 'emotes/' + item.id}
          target="_blank"
          rel="noreferrer"
          className="break-all text-sm font-semibold hover:text-[var(--accent)]"
          title={item.alias}
        >
          {item.alias}
        </a>
        <CopyName name={item.alias} />
      </div>
      {!compact && item.alias !== item.defaultName && (
        <span className="max-w-full truncate text-xs text-[var(--text-muted)]">
          {item.defaultName}
        </span>
      )}
      {mentions !== undefined && (
        <span className="text-xs tabular-nums text-[var(--accent)]">
          В чате · {mentions.toLocaleString('ru-RU')}
        </span>
      )}
      {inSet ? (
        <span className="flex items-center gap-1 text-xs text-[var(--text-muted)]">
          <Check size={12} /> В наборе
        </span>
      ) : (
        match && (
          <span className="max-w-full truncate text-xs text-[var(--accent)]">
            ≈ {match}
          </span>
        )
      )}
      {onFind && (
        <button
          className="mt-auto flex items-center gap-1 text-xs text-[var(--accent)]"
          onClick={onFind}
        >
          <Search size={12} />
          Аналоги
        </button>
      )}
    </div>
  )
}

function SetLink({ set }: { set: Collection }) {
  return (
    <a
      href={demo ? undefined : base + 'emote-sets/' + set.id}
      target="_blank"
      rel="noreferrer"
      className="inline-flex items-center gap-2 break-all text-sm font-semibold text-[var(--accent)]"
    >
      {set.name} · {set.items.length}
      {set.capacity ? ' / ' + set.capacity : ''} {!demo && <ExternalLink size={14} />}
    </a>
  )
}
const grid = 'grid grid-cols-[repeat(auto-fill,minmax(min(145px,100%),1fr))] gap-3'

function Compare({
  active,
  visible,
  id,
  setId,
  counts,
}: {
  active: Collection
  visible: boolean
  id: string
  setId: (id: string) => void
  counts?: Map<string, number>
}) {
  const [input, setInput] = useState('')
  const [filter, setFilter] = useState('diff')
  const [term, setTerm] = useState('')
  const choices = useQuery({
    queryKey: ['seventv', 'choices'],
    enabled: visible,
    queryFn: ({ signal }) => readChoices(signal),
    staleTime: 60000,
    retry: false,
  })
  const alternatives = choices.data?.filter((set) => set.id !== active.id) ?? []
  const selectedId = alternatives.some((set) => set.id === id) ? id : ''
  const other = useQuery({
    queryKey: ['seventv', 'set', id],
    enabled: visible && !!id,
    queryFn: ({ signal }) => readSet(signal, id),
    retry: false,
    staleTime: 60000,
  })
  const rows = useMemo(
    () => (other.data ? compareSets(active.items, other.data.items) : []),
    [active, other.data],
  )
  function compare(value: string) {
    if (value === active.id) return toast.error('Выберите другой набор для сравнения')
    if (value === id) void other.refetch()
    setId(value)
    setFilter('diff')
    setTerm('')
  }
  if (!visible) return null
  const filters = { diff: 'Расхождения', ...labels }
  const selected = (flags: string[], key: string) =>
    key === 'diff' ? !flags.includes('same') : flags.includes(key)
  const shown = rows.filter(
    (row) =>
      selected(row.flags, filter) &&
      [row.left, row.right].some((item) =>
        item?.alias.toLowerCase().includes(term.trim().toLowerCase()),
      ),
  )
  return (
    <>
      <form
        className="flex flex-wrap gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          const value = parseSetId(input)
          if (!value) return toast.error('Укажите ссылку на набор 7TV или его ID')
          compare(value)
        }}
      >
        <select
          aria-label="Наборы стримера 7TV"
          className={field + ' w-full flex-1 basis-72 bg-[var(--card-bg)]'}
          disabled={!alternatives.length}
          value={selectedId}
          onChange={(event) => {
            setInput('')
            compare(event.target.value)
          }}
        >
          <option disabled value="">
            {choices.isLoading
              ? 'Загружаем наборы…'
              : alternatives.length
                ? 'Выберите набор стримера'
                : 'У стримера нет других наборов'}
          </option>
          {choices.data?.map((set) => (
            <option
              key={set.id}
              value={set.id}
              disabled={set.id === active.id}
              className="bg-[var(--card-bg)]"
            >
              {set.name} · {set.owner ? '@' + set.owner + ' · ' : ''}
              {set.count}
              {set.id === active.id ? ' · активный' : ''}
            </option>
          ))}
        </select>
        <span className="self-center text-xs text-[var(--text-muted)]">или</span>
        <input
          aria-label="Второй набор"
          placeholder="Ссылка на набор 7TV или ID"
          required
          className={field + ' flex-1 basis-64'}
          value={input}
          onChange={(e) => setInput(e.target.value)}
        />
        <button className={primary} disabled={other.isFetching}>
          Сравнить
        </button>
      </form>
      {choices.error && (
        <div
          className="flex flex-wrap items-center gap-2 text-sm text-amber-300"
          role="alert"
        >
          {choices.error.message} Можно вставить ссылку или ID.
          <button type="button" className="underline" onClick={() => choices.refetch()}>
            Повторить
          </button>
        </div>
      )}
      {other.isFetching && <p>Загружаем набор…</p>}
      {other.error && <p role="alert">{other.error.message}</p>}
      {other.data && !other.error && (
        <>
          <div className="flex flex-wrap gap-2">
            {Object.entries(filters).map(([key, name]) => (
              <button
                key={key}
                className={chip}
                aria-pressed={key === filter}
                onClick={() => setFilter(key)}
              >
                {name} {rows.filter((r) => selected(r.flags, key)).length}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap gap-2">
            <input
              className={field + ' flex-1'}
              type="search"
              placeholder="Найти по имени"
              aria-label="Поиск по сравнению"
              value={term}
              onChange={(e) => setTerm(e.target.value)}
            />
            <CopyName
              bulk
              name={shown.map((r) => (r.right ?? r.left)?.alias).join('\n')}
            />
          </div>
          <div className="rounded-xl border border-white/10 bg-[var(--card-bg)]">
            <div className="grid grid-cols-2 gap-3 p-3 md:grid-cols-[1fr_1fr_12rem]">
              <div>
                Активный
                <br />
                <SetLink set={active} />
              </div>
              <div>
                Второй
                <br />
                <SetLink set={other.data} />
              </div>
            </div>
            {shown.map(({ left, right, flags }) => (
              <div
                key={JSON.stringify([left?.id, left?.alias, right?.id, right?.alias])}
                className="grid grid-cols-2 items-center gap-3 border-t border-white/10 p-3 md:grid-cols-[1fr_1fr_12rem]"
              >
                {left ? (
                  <Tile
                    item={left}
                    compact
                    mentions={counts ? (counts.get(left.id) ?? 0) : undefined}
                  />
                ) : (
                  <span>—</span>
                )}
                {right ? (
                  <Tile
                    item={right}
                    compact
                    mentions={counts ? (counts.get(right.id) ?? 0) : undefined}
                  />
                ) : (
                  <span>—</span>
                )}
                <div className="col-span-2 flex flex-wrap gap-1 text-xs md:col-span-1">
                  {flags.map((flag) => (
                    <span
                      key={flag}
                      className={
                        flag === 'casing' ? 'text-amber-300' : 'text-[var(--accent)]'
                      }
                    >
                      {labels[flag]}
                    </span>
                  ))}
                </div>
              </div>
            ))}
            {!shown.length && (
              <p className="p-5">По выбранным условиям ничего не найдено.</p>
            )}
          </div>
        </>
      )}
    </>
  )
}

function History() {
  const [term, setTerm] = useState('')
  const [setId, setSetId] = useState('')
  const choices = useQuery({
    queryKey: ['seventv', 'choices'],
    queryFn: ({ signal }) => readChoices(signal),
    staleTime: 60000,
    retry: false,
  })
  const query = useDebouncedValue(term.trim())
  const more = useRef<HTMLDivElement>(null)
  const feed = useInfiniteQuery({
    queryKey: ['seventv', 'history', query, setId],
    initialPageParam: 1,
    queryFn: ({ signal, pageParam }) => readHistory(signal, pageParam, query, setId),
    getNextPageParam: (page, _, pageParam) => (page.has_more ? pageParam + 1 : undefined),
    retry: false,
    staleTime: 60000,
    refetchInterval: (state) => {
      const first = state.state.data?.pages[0]
      return first && !first.synced_at && !first.failed ? 10000 : false
    },
    refetchOnWindowFocus: false,
  })
  const { fetchNextPage, hasNextPage, isFetching, isError } = feed
  useEffect(() => {
    const target = more.current
    if (!target || !hasNextPage || isFetching || isError) return
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry?.isIntersecting) void fetchNextPage({ cancelRefetch: false })
      },
      { rootMargin: '300px' },
    )
    observer.observe(target)
    return () => observer.disconnect()
  }, [fetchNextPage, hasNextPage, isFetching, isError, query, setId])
  const summary = feed.data?.pages[0]
  const sets = new Map(choices.data?.map((x) => [x.id, x.name]))
  const events = [
    ...new Map(
      feed.data?.pages.flatMap((page) =>
        page.items.map((item) => [item.id, item] as const),
      ),
    ).values(),
  ]
  const actions = { add: 'Добавлен', remove: 'Удалён', rename: 'Переименован' }
  return (
    <>
      <div className="flex flex-wrap gap-2">
        <input
          className={field + ' flex-1 basis-60'}
          type="search"
          maxLength={100}
          placeholder="Имя, старое имя или ID смайлика"
          aria-label="Поиск по истории"
          value={term}
          onChange={(e) => setTerm(e.target.value)}
        />
        <select
          className={field + ' bg-[var(--card-bg)]'}
          aria-label="Набор в истории"
          value={setId}
          onChange={(e) => setSetId(e.target.value)}
        >
          <option value="">Все наборы в ленте</option>
          {choices.data?.map((x) => (
            <option key={x.id} value={x.id}>
              {x.name}
            </option>
          ))}
        </select>
      </div>
      {summary && (
        <>
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <span>Найдено событий: {summary.total}</span>
            <span className="text-[var(--text-muted)]">
              {summary.synced_at
                ? 'Архив обновлён ' +
                  new Date(summary.synced_at + 'Z').toLocaleString('ru-RU')
                : summary.failed
                  ? 'Архив загружен частично'
                  : 'Идёт первая загрузка истории…'}
            </span>
            <button
              className="underline"
              disabled={feed.isFetching}
              onClick={() => feed.refetch()}
            >
              Обновить результаты
            </button>
          </div>
          {summary.failed && (
            <p role="alert" className="text-amber-300">
              Не удалось обновить архив. Показаны сохранённые события. Сервер повторит
              попытку автоматически.
            </p>
          )}
          <p className="text-xs text-[var(--text-muted)]">
            Поиск по всему архиву показывает все изменения найденных смайликов по ID. 7TV
            отдаёт до 1 000 последних событий профиля. Более ранние записи доступны, если
            они уже сохранены.
          </p>
        </>
      )}
      {events.map((item) => (
        <div
          key={item.id}
          className="flex flex-wrap items-center gap-3 border-b border-white/10 py-2 text-sm"
        >
          <span className="text-[var(--text-muted)]">
            {new Date(item.created_at + 'Z').toLocaleString('ru-RU')}
          </span>
          <span className="break-all">{sets.get(item.set_id) ?? item.set_id}</span>
          <span className="text-[var(--accent)]">{actions[item.kind]}</span>
          <a
            className="break-all font-semibold hover:underline"
            href={demo ? undefined : base + 'emotes/' + item.emote_id}
            target="_blank"
            rel="noreferrer"
          >
            {item.old_alias && item.old_alias + ' → '}
            {item.alias ?? item.emote_id}
          </a>
          <CopyName name={item.alias ?? item.emote_id} />
        </div>
      ))}
      {feed.isLoading && <p>Загружаем историю…</p>}
      {feed.error ? (
        <p role="alert">
          Не удалось загрузить историю.{' '}
          <button
            className="underline"
            onClick={() =>
              feed.isFetchNextPageError ? feed.fetchNextPage() : feed.refetch()
            }
          >
            Повторить
          </button>
        </p>
      ) : (
        summary?.synced_at && !events.length && <p>Совпадений нет.</p>
      )}
      <div ref={more}>{feed.isFetchingNextPage && 'Загружаем ещё…'}</div>
    </>
  )
}

export function SevenTvView() {
  const { isAdmin, user } = useAuth()
  const status = useSevenTvStatus()
  const [open, setOpen] = useState(false)
  const [tab, setTab] = useState<keyof typeof tabs>('active')
  const [term, setTerm] = useState('')
  const [tag, setTag] = useState('christmas')
  const [name, setName] = useState('')
  const [request, setRequest] = useState({ tag: 'christmas', query: '', page: 1 })
  const active = useQuery({
    queryKey: ['seventv', 'active'],
    enabled: isAdmin,
    queryFn: ({ signal }) => readSet(signal),
    retry: false,
    staleTime: 60000,
  })
  const theme = useQuery({
    queryKey: ['seventv', 'theme', request],
    enabled: isAdmin && tab === 'theme',
    queryFn: ({ signal }) => searchTag(signal, request.tag, request.query, request.page),
    retry: false,
    staleTime: 120000,
  })
  const collection = active.data
  const [otherId, setOtherId] = useState('')
  const [mode, setMode] = useState('0')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [range, setRange] = useState<Period | null>(null)
  const comparison = tab === 'compare' ? otherId : undefined
  const period = mode === 'custom' ? range : mode === '0' ? null : { days: Number(mode) }
  const showStats = tab === 'active' || (tab === 'compare' && !!otherId)

  const [ascending, setAscending] = useState(false)
  const popularity = useQuery({
    queryKey: ['seventv', 'popularity', collection?.id, period, comparison],
    enabled: isAdmin && showStats && !!collection && !!period,
    queryFn: ({ signal }) => readPopularity(signal, period!, comparison),
    staleTime: 300000,
    retry: false,
  })
  const counts = popularity.data?.counts
  const names = useMemo(() => themeIndex(collection?.items ?? []), [collection])
  const ids = useMemo(() => new Set(collection?.items.map((x) => x.id)), [collection])
  const items =
    collection?.items.filter((item) =>
      [item.alias, item.defaultName, ...item.tags].some((x) =>
        x.toLowerCase().includes(term.toLowerCase().trim()),
      ),
    ) ?? []
  if (counts)
    items.sort((a, b) => {
      const diff = (counts.get(a.id) ?? 0) - (counts.get(b.id) ?? 0)
      return (ascending ? diff : -diff) || a.alias.localeCompare(b.alias)
    })
  const matches = (theme.data?.items ?? [])
    .map((item) => ({ item, match: analogue(item, request.tag, names) }))
    .sort((a, b) => Number(!!b.match) - Number(!!a.match))
  const pages = Math.min(100, theme.data?.pageCount ?? 0)
  const search = (query: string) => {
    const key = tag.trim().replace(/^#/, '').toLowerCase()
    if (!/^[\p{L}\p{N}_-]{1,50}$/u.test(key))
      return toast.error('Введите один тег без пробелов')
    setName(query)
    setRequest({ tag: key, query: query.trim(), page: 1 })
    setTab('theme')
  }

  return (
    <div className="min-w-0 flex-1">
      <SectionHeader
        title="7TV"
        subtitle={collection && <SetLink set={collection} />}
        action={
          <button
            className={button}
            disabled={!status.data || !user?.can_write}
            onClick={() => setOpen(true)}
          >
            <Coins size={16} className="text-[var(--accent)]" />
            Смайлики за баллы · {status.data?.enabled ? 'Вкл.' : 'Выкл.'}
          </button>
        }
      >
        <button
          className={button}
          aria-label="Обновить активный набор"
          disabled={active.isFetching}
          onClick={() => {
            void active.refetch()
            if (showStats && period && collection) void popularity.refetch()
          }}
        >
          <RefreshCw size={16} className={active.isFetching ? 'animate-spin' : ''} />
        </button>
      </SectionHeader>
      <div className="space-y-4 p-3 sm:p-6">
        <div className="flex flex-wrap gap-2">
          {(Object.keys(tabs) as (keyof typeof tabs)[]).map((key) => (
            <button
              className={chip}
              key={key}
              aria-pressed={tab === key}
              onClick={() => {
                if (key === 'compare' && mode === '0') setMode('7')
                setTab(key)
              }}
            >
              {tabs[key]}
            </button>
          ))}
        </div>
        {status.error && (
          <p role="alert">Настройки наград недоступны. {status.error.message}</p>
        )}
        {active.isLoading && <p>Загружаем активный набор…</p>}
        {active.error && (
          <p role="alert" className="text-amber-300">
            {active.error.message}
          </p>
        )}
        {collection && showStats && (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Сортировка смайликов"
                value={mode}
                onChange={(e) => setMode(e.target.value)}
                className={field + ' bg-[var(--card-bg)]'}
              >
                <option value="0">
                  {tab === 'active' ? 'Порядок 7TV' : 'Без статистики'}
                </option>
                <option value="1">Популярность за сутки</option>
                <option value="7">Популярность за 7 дней</option>
                <option value="30">Популярность за 30 дней</option>
                <option value="custom">Свой период</option>
              </select>
              {mode === 'custom' && (
                <form
                  className="flex flex-wrap items-center gap-2 text-sm"
                  onSubmit={(e) => {
                    e.preventDefault()
                    const start = new Date(from + 'T00:00:00')
                    const end = new Date(to + 'T00:00:00')
                    end.setDate(end.getDate() + 1)
                    setRange({ start: start.toISOString(), end: end.toISOString() })
                  }}
                >
                  <label>
                    С{' '}
                    <input
                      className={field + ' [color-scheme:dark]'}
                      aria-label="Начало периода"
                      required
                      type="date"
                      value={from}
                      onChange={(e) => {
                        setFrom(e.target.value)
                        setRange(null)
                      }}
                    />
                  </label>
                  <label>
                    по{' '}
                    <input
                      className={field + ' [color-scheme:dark]'}
                      aria-label="Конец периода"
                      required
                      type="date"
                      min={from}
                      value={to}
                      onChange={(e) => {
                        setTo(e.target.value)
                        setRange(null)
                      }}
                    />
                  </label>
                  <button className={button} disabled={!from || !to || from > to}>
                    Применить
                  </button>
                  {from && to && from > to && (
                    <span role="alert">Конец периода раньше начала</span>
                  )}
                </form>
              )}
              {period && tab === 'active' && (
                <button className={button} onClick={() => setAscending(!ascending)}>
                  {ascending ? '↑ Сначала редкие' : '↓ Сначала частые'}
                </button>
              )}
            </div>
            {period && (
              <p className="text-xs text-[var(--text-muted)]">
                {popularity.isLoading
                  ? 'Считаем упоминания…'
                  : 'Считаем по ID смайлика с учётом смены набора и прежних имён. Регистр важен. У одного смайлика в разных наборах общий счётчик.'}
              </p>
            )}
            {popularity.data?.partial && (
              <p role="status" className="text-xs text-amber-300">
                История неполная. Часть упоминаний могла не попасть в статистику. Спорные
                совпадения исключены.
              </p>
            )}
            {popularity.error && (
              <p role="alert">
                Не удалось обновить статистику.{' '}
                <button className="underline" onClick={() => popularity.refetch()}>
                  Повторить
                </button>
              </p>
            )}
          </>
        )}
        {tab === 'history' && <History />}
        {tab === 'active' && collection && (
          <>
            <div className="flex flex-wrap items-center gap-3">
              <input
                type="search"
                className={field + ' flex-1 basis-56'}
                placeholder="Название, псевдоним или тег"
                aria-label="Найти смайлик"
                value={term}
                onChange={(e) => setTerm(e.target.value)}
              />
              <span className="text-xs text-[var(--text-muted)]">
                {items.length} из {collection.items.length}
              </span>
              <CopyName bulk name={items.map((x) => x.alias).join('\n')} />
            </div>
            <div className={grid}>
              {items.map((item) => (
                <Tile
                  item={item}
                  key={keyOf(item)}
                  mentions={counts ? (counts.get(item.id) ?? 0) : undefined}
                  onFind={() => search(item.defaultName)}
                />
              ))}
            </div>
            {!items.length && (
              <p>{collection.items.length ? 'Ничего не найдено' : 'Набор пуст'}</p>
            )}
          </>
        )}
        {collection && (
          <div hidden={tab !== 'compare'} className="space-y-4">
            <Compare
              id={otherId}
              setId={setOtherId}
              counts={tab === 'compare' ? counts : undefined}
              active={collection}
              visible={tab === 'compare'}
            />
          </div>
        )}
        {tab === 'theme' && (
          <>
            <form
              className="flex flex-wrap gap-2"
              onSubmit={(e) => {
                e.preventDefault()
                search(name)
              }}
            >
              <input
                required
                maxLength={50}
                aria-label="Общий тег"
                placeholder="Общий тег"
                className={field + ' w-44'}
                value={tag}
                onChange={(e) => setTag(e.target.value)}
              />
              <input
                type="search"
                maxLength={100}
                aria-label="Название аналога"
                placeholder="Имя смайлика (необязательно)"
                className={field + ' flex-1 basis-60'}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
              <button className={primary}>
                <Search size={16} />
                Найти
              </button>
            </form>
            {theme.isLoading && <p>Ищем смайлики…</p>}
            {theme.error && <p role="alert">{theme.error.message}</p>}
            {theme.data && (
              <>
                <div className="flex flex-wrap items-center gap-3 text-sm">
                  <span className="text-[var(--accent)]">
                    #{request.tag} {request.query} · {theme.data.totalCount}
                  </span>
                  <span className="text-[var(--text-muted)]">
                    ≈ возможный аналог из активного набора
                  </span>
                  {pages > 1 && (
                    <div className="ml-auto flex items-center gap-2">
                      <button
                        aria-label="Назад"
                        className={button}
                        disabled={request.page === 1}
                        onClick={() => setRequest({ ...request, page: request.page - 1 })}
                      >
                        <ChevronLeft size={16} />
                      </button>
                      {request.page} / {pages}
                      <button
                        aria-label="Дальше"
                        className={button}
                        disabled={request.page >= pages}
                        onClick={() => setRequest({ ...request, page: request.page + 1 })}
                      >
                        <ChevronRight size={16} />
                      </button>
                    </div>
                  )}
                </div>
                <div className={grid}>
                  {matches.map(({ item, match }) => (
                    <Tile
                      key={item.id}
                      item={item}
                      match={match}
                      inSet={ids.has(item.id)}
                    />
                  ))}
                </div>
                {!matches.length && (
                  <p>Попробуйте сократить название или изменить тег.</p>
                )}
              </>
            )}
          </>
        )}
      </div>
      {open && status.data && (
        <SevenTvRewards seven={status.data} close={() => setOpen(false)} />
      )}
    </div>
  )
}
