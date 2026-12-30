import { UserName } from '@/components/entity/UserName'
import { useMemo, useState } from 'react'
import { CalendarDays, Hash, LoaderCircle, MessageSquareText, RefreshCw, UserRound } from 'lucide-react'

import { SectionHeader } from '@/components/layout/SectionHeader'
import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { Pagination } from '@/components/ui/Pagination'
import { SearchInput } from '@/components/ui/SearchInput'
import { useAuth } from '@/features/auth/context'
import { useChatLogs } from '@/features/bot/useChatLogs'
import { formatDateTime, formatNumber } from '@/lib/format'

const PAGE_SIZE = 100

function todayKey(): string {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${now.getFullYear()}-${month}-${day}`
}

function inputClass(extra = ''): string {
  return `h-9 rounded-md border border-white/15 bg-[var(--card-bg)] px-2.5 text-sm text-[var(--text)] outline-none transition-colors placeholder:text-[var(--text-muted)] focus:border-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-70 ${extra}`
}

/** Чат-логи с серверным разграничением доступа по роли и user_id. */
export function LogsView() {
  const { user, isAuthenticated, canEdit } = useAuth()
  const ownLogin = user?.login ?? user?.display_name ?? ''
  const [channel] = useState('Tabula')
  const [userDraft, setUserDraft] = useState('')
  const [dateDraft, setDateDraft] = useState(todayKey)
  const [textDraft, setTextDraft] = useState('')
  const [submitted, setSubmitted] = useState({ date: todayKey(), user: '', text: '' })
  const [offset, setOffset] = useState(0)

  const params = useMemo(
    () => ({
      date: submitted.date,
      user: (canEdit ? submitted.user : ownLogin) || undefined,
      text: submitted.text || undefined,
      limit: PAGE_SIZE,
      offset,
    }),
    [canEdit, offset, ownLogin, submitted],
  )
  const query = useChatLogs(params, isAuthenticated && (canEdit || Boolean(ownLogin)))
  const page = query.data

  const load = () => {
    setOffset(0)
    setSubmitted({
      date: dateDraft || todayKey(),
      user: canEdit ? userDraft.trim() : ownLogin,
      text: textDraft.trim(),
    })
  }

  return (
    <main className="flex min-w-0 flex-1 flex-col">
      <SectionHeader
        title="Логи"
        plainTitle
        subtitle={page ? `Показано ${formatNumber(page.items.length)} из ${formatNumber(page.total)}` : 'Архив сообщений чата'}
        stats={page ? <div className="flex items-center gap-1.5 text-xs text-[var(--text-muted)]"><MessageSquareText className="h-4 w-4 text-[var(--accent)]" />{formatNumber(page.total)}</div> : undefined}
        action={
          <div className="flex max-w-full flex-wrap items-center gap-2">
            <label className="flex items-center gap-1.5 text-xs text-[var(--text-muted)]">
              <span className="sr-only">Канал</span>
              <Hash className="h-4 w-4 text-[var(--accent)]" />
              <input className={inputClass('w-28')} value={channel} readOnly aria-label="Канал" />
            </label>
            <label className="flex items-center gap-1.5 text-xs text-[var(--text-muted)]">
              <UserRound className="h-4 w-4 text-[var(--accent)]" />
              <input
                className={inputClass('w-36')}
                value={canEdit ? userDraft : ownLogin}
                onChange={(event) => setUserDraft(event.target.value)}
                readOnly={!canEdit}
                placeholder={canEdit ? 'Все пользователи' : undefined}
                aria-label="Пользователь"
              />
            </label>
            <label className="flex items-center gap-1.5 text-xs text-[var(--text-muted)]">
              <CalendarDays className="h-4 w-4 text-[var(--accent)]" />
              <input
                className={inputClass('w-36')}
                type="date"
                value={dateDraft}
                onChange={(event) => setDateDraft(event.target.value)}
                aria-label="Дата"
              />
            </label>
            <button
              type="button"
              onClick={load}
              disabled={query.isFetching}
              className="flex h-9 items-center gap-1.5 rounded-md bg-[var(--accent)] px-3 text-sm font-medium text-black transition-opacity hover:opacity-90 disabled:cursor-wait disabled:opacity-60"
            >
              {query.isFetching ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
              Загрузить
            </button>
          </div>
        }
      >
        <SearchInput
          value={textDraft}
          onChange={setTextDraft}
          placeholder="Поиск в сообщениях"
          className="w-full min-w-48 sm:w-64"
        />
      </SectionHeader>

      <div className="flex min-h-0 flex-1 flex-col overflow-auto p-2 sm:p-4">
        {query.isLoading ? (
          <div className="flex flex-1 items-center justify-center p-8 text-sm text-[var(--text-muted)]">
            <LoaderCircle className="mr-2 h-5 w-5 animate-spin text-[var(--accent)]" />Загрузка логов…
          </div>
        ) : query.isError ? (
          <ErrorState error={query.error} />
        ) : !page?.items.length ? (
          <EmptyState title="Сообщений нет" hint="Измените дату или фильтры и нажмите «Загрузить»." />
        ) : (
          <div className="overflow-hidden rounded-lg border border-white/10 bg-[var(--card-bg)]">
            <div className="hidden grid-cols-[170px_180px_minmax(0,1fr)] gap-3 border-b border-white/10 px-4 py-2 text-xs uppercase tracking-wider text-[var(--text-muted)] md:grid">
              <span>Дата</span><span>Пользователь</span><span>Сообщение</span>
            </div>
            <div className="divide-y divide-white/10">
              {page.items.map((item) => (
                <article key={item.id} className="grid gap-1 px-3 py-3 transition-colors hover:bg-white/[0.04] md:grid-cols-[170px_180px_minmax(0,1fr)] md:items-start md:gap-3 md:px-4">
                  <time dateTime={item.created_at} className="text-xs text-amber-300/90 md:pt-0.5">{formatDateTime(item.created_at)}</time>
                  <span className="truncate text-sm font-medium text-[var(--accent)]" title={item.display_name ?? item.login}><UserName login={item.login}>{item.display_name ?? item.login}</UserName></span>
                  <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-[var(--text)]">{item.message}</p>
                </article>
              ))}
            </div>
          </div>
        )}
        {page ? <Pagination total={page.total} limit={PAGE_SIZE} offset={offset} onChange={setOffset} /> : null}
      </div>
    </main>
  )
}

