import type { ReactNode } from 'react'
import { ArrowLeft, CalendarDays, Users, Activity } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'

import type { BotCommandDetailView } from '@/api/types'
import { SectionBar } from '@/components/layout/SectionBar'
import { SectionHeader } from '@/components/layout/SectionHeader'
import { SectionPanel } from '@/components/layout/SectionPanel'
import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { Skeleton } from '@/components/ui/Skeleton'
import { useBotCommandDetail } from '@/features/bot/useBotCommands'
import { formatDateTime, formatNumber } from '@/lib/format'

const ACCESS_LABEL: Record<string, string> = {
  user: 'Пользователь',
  editor: 'Редактор',
  admin: 'Админ',
}

function UsageStats({ command }: { command: BotCommandDetailView }) {
  const max = Math.max(1, ...command.usage_by_month.map((entry) => entry.count))
  return (
    <section className="rounded-xl border border-white/10 bg-[var(--card-bg)] p-4 sm:p-5">
      <h2 className="mb-4 font-social text-sm uppercase tracking-wide text-[var(--accent)]">
        Использование команды
      </h2>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat
          icon={<Activity className="h-4 w-4" />}
          label="Всего"
          value={command.usage_count}
        />
        <Stat
          icon={<CalendarDays className="h-4 w-4" />}
          label="За 30 дней"
          value={command.usage_last_30_days}
        />
        <Stat
          icon={<Users className="h-4 w-4" />}
          label="Уникальных пользователей"
          value={command.unique_users}
        />
        <Stat
          icon={<CalendarDays className="h-4 w-4" />}
          label="Последний запуск"
          value={command.last_used_at ? formatDateTime(command.last_used_at) : '—'}
        />
      </div>
      {command.usage_by_month.length ? (
        <div className="mt-6">
          <p className="mb-3 text-xs uppercase tracking-wide text-[var(--text-muted)]">
            По месяцам
          </p>
          <div className="flex h-28 items-end gap-2 overflow-x-auto border-b border-white/10 pb-1">
            {command.usage_by_month.map((entry) => (
              <div
                key={entry.month}
                className="flex h-full min-w-8 flex-col items-center justify-end gap-1"
                title={`${entry.month}: ${formatNumber(entry.count)}`}
              >
                <span className="text-[10px] text-[var(--text-muted)]">
                  {entry.count ? formatNumber(entry.count) : ''}
                </span>
                <div
                  className="w-5 rounded-t bg-[var(--accent)]"
                  style={{
                    height: `${Math.max(4, (entry.count / max) * 68)}%`,
                  }}
                />
                <span className="text-[9px] text-[var(--text-muted)]">
                  {entry.month.slice(5)}
                </span>
              </div>
            ))}
          </div>
        </div>
      ) : (
        <p className="mt-4 text-xs text-[var(--text-muted)]">
          Статистика появится после успешных вызовов команды.
        </p>
      )}
    </section>
  )
}

function Stat({
  icon,
  label,
  value,
}: {
  icon: ReactNode
  label: string
  value: string | number
}) {
  return (
    <div className="min-w-0 rounded-lg bg-white/[0.04] p-3">
      <div className="flex items-center gap-2 text-[var(--accent)]">
        {icon}
        <span className="truncate text-xs text-[var(--text-muted)]">{label}</span>
      </div>
      <div className="mt-2 break-words text-lg font-semibold text-[var(--text)]">
        {typeof value === 'number' ? formatNumber(value) : value}
      </div>
    </div>
  )
}

function CommandContent({ command }: { command: BotCommandDetailView }) {
  const displayName = command.name.startsWith('!') ? command.name : `!${command.name}`
  return (
    <div className="flex flex-1 flex-col gap-5 p-4 sm:p-6">
      <section className="rounded-xl border border-white/10 bg-[var(--card-bg)] p-4 sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="font-social text-xl text-[var(--accent)]">{displayName}</p>
            <p className="mt-2 text-sm text-[var(--text)]">{command.description}</p>
          </div>
          <span
            className={
              command.access_level === 'admin'
                ? 'rounded-full border border-red-400/30 bg-red-400/10 px-3 py-1 text-xs text-red-300'
                : command.access_level === 'editor'
                  ? 'rounded-full border border-amber-300/30 bg-amber-300/10 px-3 py-1 text-xs text-amber-200'
                  : 'rounded-full border border-white/15 bg-white/5 px-3 py-1 text-xs text-[var(--text-muted)]'
            }
          >
            {ACCESS_LABEL[command.access_level] ?? ACCESS_LABEL.user}
          </span>
        </div>
        {command.aliases.length ? (
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <span className="text-xs text-[var(--text-muted)]">Алиасы:</span>
            {command.aliases.map((alias) => (
              <code
                key={alias}
                className="rounded bg-white/[0.06] px-2 py-1 text-xs text-[var(--text)]"
              >
                !{alias}
              </code>
            ))}
          </div>
        ) : null}
      </section>

      <section className="rounded-xl border border-white/10 bg-[var(--card-bg)] p-4 sm:p-5">
        <h2 className="mb-3 font-social text-sm uppercase tracking-wide text-[var(--accent)]">
          Как использовать
        </h2>
        <p className="whitespace-pre-line text-sm leading-relaxed text-[var(--text)]">
          {command.details}
        </p>
        {command.bot_name !== 'self' ? (
          <p className="mt-3 text-xs text-[var(--text-muted)]">
            Команда внешнего бота: {command.bot_name}
          </p>
        ) : null}
      </section>

      <section className="rounded-xl border border-white/10 bg-[var(--card-bg)] p-4 sm:p-5">
        <h2 className="mb-3 font-social text-sm uppercase tracking-wide text-[var(--accent)]">
          Примеры
        </h2>
        {command.examples.length ? (
          <div className="space-y-2">
            {command.examples.map((example) => (
              <pre
                key={example}
                className="overflow-x-auto rounded-lg bg-black/20 px-3 py-2 text-sm text-[var(--text)]"
              >
                <code>{example}</code>
              </pre>
            ))}
          </div>
        ) : (
          <p className="text-sm text-[var(--text-muted)]">
            Примеры для этой команды пока не добавлены.
          </p>
        )}
      </section>

      <UsageStats command={command} />
    </div>
  )
}

export function BotCommandDetailPage() {
  const { commandName = '' } = useParams()
  const query = useBotCommandDetail(commandName)

  return (
    <div data-section="commands" className="flex flex-1 flex-col bg-[var(--section-bg)]">
      <SectionBar />
      <div className="flex flex-1">
        <SectionPanel />
        <div className="flex min-w-0 flex-1 flex-col">
          <SectionHeader
            title={query.data ? `!${query.data.name.replace(/^!/, '')}` : 'Команда'}
            action={
              <Link
                to="/tabula/commands"
                className="inline-flex items-center gap-1.5 text-sm text-[var(--text-muted)] transition-colors hover:text-[var(--accent)]"
              >
                <ArrowLeft className="h-4 w-4" />
                Все команды
              </Link>
            }
          />
          {query.isPending ? (
            <div className="space-y-4 p-6">
              <Skeleton className="h-32" />
              <Skeleton className="h-36" />
              <Skeleton className="h-40" />
            </div>
          ) : query.isError ? (
            <ErrorState error={query.error} onRetry={() => void query.refetch()} />
          ) : query.data ? (
            <CommandContent command={query.data} />
          ) : (
            <EmptyState title="Команда не найдена" />
          )}
        </div>
      </div>
    </div>
  )
}
