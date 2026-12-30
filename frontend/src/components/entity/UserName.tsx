import { useState, useSyncExternalStore, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { queryClient } from '@/app/queryClient'
import { api } from '@/api/client'
import type { components } from '@/api/schema'
import './userName.css'

type Style = components['schemas']['NameStyle']
type Mode = 'all' | 'twitch' | 'off'
const preference = 'streamflow.nicknameStyle.' + import.meta.env.MODE
function readMode(): Mode {
  try {
    const value = localStorage.getItem(preference)
    if (value === 'off' || value === 'twitch') return value
  } catch {
    /* Private browsing can disable storage. */
  }
  return 'all'
}
let mode = readMode()
const listeners = new Set<() => void>()
function notify() {
  for (const listener of listeners) listener()
}
function storage(event: StorageEvent) {
  if (event.key === preference || event.key === null) {
    mode = readMode()
    notify()
  }
}
function subscribe(listener: () => void) {
  if (!listeners.size) window.addEventListener('storage', storage)
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
    if (!listeners.size) window.removeEventListener('storage', storage)
  }
}
const snapshot = () => mode
export function NamePreference() {
  const value = useSyncExternalStore(subscribe, snapshot)
  return (
    <label className="block border-b border-white/10 px-3 py-2 text-xs text-[var(--text-muted)]">
      Оформление никнеймов
      <select
        className="mt-1 w-full rounded border border-white/15 bg-[var(--card-bg)] p-1.5 text-sm text-[var(--text)]"
        value={value}
        onChange={(event) => {
          mode = event.target.value as Mode
          try {
            localStorage.setItem(preference, mode)
          } catch {
            /* Keep the in-memory preference. */
          }
          notify()
        }}
      >
        <option value="all">Twitch + 7TV</option>
        <option value="twitch">Только Twitch</option>
        <option value="off">Без оформления</option>
      </select>
    </label>
  )
}

const waiting = new Map<string, (value: Style) => void>()
let timer: ReturnType<typeof setTimeout> | undefined
async function flush() {
  timer = undefined
  const batch = Array.from(waiting.entries()).slice(0, 50)
  for (const [key] of batch) waiting.delete(key)
  if (waiting.size) timer = setTimeout(flush, 60)
  let results: Record<string, Style> = {}
  try {
    results = (
      await api.get<Record<string, Style>>('/users/styles', {
        params: { keys: batch.map(([key]) => key) },
      })
    ).data
  } catch {
    /* Cosmetics are optional. Keep names visible during outages. */
  }
  for (const [key, resolve] of batch)
    resolve(Object.hasOwn(results, key) ? results[key] : { pending: false })
}
function load(key: string) {
  return new Promise<Style>((resolve) => {
    waiting.set(key, resolve)
    timer ??= setTimeout(flush, 20)
  })
}
function readable(color?: string | null) {
  if (!color || !/^#[a-f0-9]{6}$/i.test(color)) return undefined
  const rgb = [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16))
  const brightness = rgb[0] * 0.299 + rgb[1] * 0.587 + rgb[2] * 0.114
  return brightness >= 135
    ? color
    : 'rgb(' +
        rgb
          .map((n) =>
            Math.round(n + ((255 - n) * (135 - brightness)) / (255 - brightness)),
          )
          .join(' ') +
        ')'
}

// Large filters and lotto boards can contain hundreds of names.
const visible = new WeakMap<Element, () => void>()
let observer: IntersectionObserver | undefined
function watch(element: HTMLSpanElement, reveal: () => void) {
  observer ??= new IntersectionObserver(
    (entries) => {
      for (const entry of entries) if (entry.isIntersecting) visible.get(entry.target)?.()
    },
    { rootMargin: '160px' },
  )
  visible.set(element, reveal)
  observer.observe(element)
  return () => {
    observer?.unobserve(element)
    visible.delete(element)
  }
}

export function UserName({
  login,
  ticket,
  twitchId,
  creator,
  children,
}: {
  login?: string | null
  ticket?: number
  twitchId?: string
  creator?: number | null
  children: ReactNode
}) {
  const preference = useSyncExternalStore(subscribe, snapshot)
  const [seen, setSeen] = useState(typeof IntersectionObserver === 'undefined')
  const key = creator
    ? 'c:' + creator
    : ticket
      ? 't:' + ticket
      : twitchId
        ? 'i:' + twitchId
        : (login?.trim().toLowerCase() ?? '')
  if (!key || preference === 'off') return <>{children}</>
  if (!seen)
    return (
      <span ref={(node) => (node ? watch(node, () => setSeen(true)) : undefined)}>
        {children}
      </span>
    )
  return (
    <StyledName identity={key} mode={preference}>
      {children}
    </StyledName>
  )
}

function StyledName({
  identity: key,
  mode,
  children,
}: {
  identity: string
  mode: Mode
  children: ReactNode
}) {
  const { data } = useQuery(
    {
      queryKey: ['nickname', key],
      queryFn: () => load(key),
      staleTime: 300000,
      refetchInterval: (q) =>
        q.state.data?.pending && q.state.dataUpdateCount < 6 ? 15000 : false,
    },
    queryClient,
  )
  const color = readable(data?.color)
  const paint = mode === 'all' ? data?.paint : null
  if (!color && !paint) return <>{children}</>
  return (
    <span
      className={paint ? 'nickname nickname-paint' : 'nickname'}
      style={
        paint
          ? {
              backgroundImage: paint.background,
              backgroundColor: color ?? '#eee',
              filter: paint.shadow || undefined,
            }
          : { color }
      }
    >
      {children}
    </span>
  )
}
