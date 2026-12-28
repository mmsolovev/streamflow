import { useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, Gamepad2, PartyPopper, Radio } from 'lucide-react'
import { Fragment, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { api } from '@/api/client'
import type { components } from '@/api/schema'
import { SectionHeader } from '@/components/layout/SectionHeader'
import { ErrorState } from '@/components/ui/ErrorState'
import { dayjs } from '@/lib/dayjs'
import { formatDateKey, formatTime, hasReleaseTime } from '@/lib/format'
import './calendar.css'

type Holiday = components['schemas']['CalendarHoliday']
type Event = components['schemas']['CalendarEvent']
const kinds = {
  streams: { label: 'Стримы', title: 'Стрим', icon: Radio, param: 'stream_id' },
  releases: { label: 'Релизы', title: 'Релиз', icon: Gamepad2, param: 'game_id' },
}
const filters = { ...kinds, holidays: { label: 'Праздники', icon: PartyPopper } }
const weekdays = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']
const monthPattern = /^[1-9]\d{3}-(0[1-9]|1[0-2])$/

function EventLink({ event }: { event: Event }) {
  const { icon: Icon, title, param } = kinds[event.kind]
  const time =
    event.kind === 'streams' || hasReleaseTime(event.starts_at)
      ? formatTime(event.starts_at)
      : ''
  const label = [title, time, event.title].filter(Boolean).join(' · ')
  return (
    <Link
      className="cal-event"
      data-section={event.kind}
      to={`/tabula/${event.kind}?${param}=${event.id}`}
      title={label}
      aria-label={label}
    >
      <Icon size={15} className="shrink-0" aria-hidden />
      <span className="line-clamp-2 min-w-0 [overflow-wrap:anywhere]">
        {time && <b className="mr-1">{time}</b>}
        {event.title}
      </span>
    </Link>
  )
}

export function CalendarView() {
  const [params, setParams] = useSearchParams()
  const today = dayjs()
  const requested = params.get('month') ?? ''
  const month = monthPattern.test(requested)
    ? dayjs(requested + '-01')
    : today.startOf('month')
  const first = month.subtract((month.day() + 6) % 7, 'day')
  const length = Math.ceil((month.daysInMonth() + month.diff(first, 'day')) / 7) * 7
  const start = first.utc().format('YYYY-MM-DDTHH:mm:ss')
  const end = first.add(length, 'day').utc().format('YYYY-MM-DDTHH:mm:ss')
  const query = useQuery({
    queryKey: ['calendar', start, end],
    queryFn: async ({ signal }) =>
      (await api.get<Event[]>('/calendar', { params: { start, end }, signal })).data,
  })
  const hidden = params.getAll('hide')
  const toggle = (kind: string) => {
    const next = new URLSearchParams(params)
    if (hidden.includes(kind)) next.delete('hide', kind)
    else next.append('hide', kind)
    setParams(next, { replace: true })
  }
  const range = {
    start: first.format('YYYY-MM-DD'),
    end: first.add(length, 'day').format('YYYY-MM-DD'),
  }
  const holidays = useQuery({
    queryKey: ['calendar', 'holidays', range],
    queryFn: async ({ signal }) =>
      (
        await api.get<Record<string, Holiday[]>>('/calendar/holidays', {
          params: range,
          signal,
        })
      ).data,
    staleTime: 60_000,
  })
  const holidaysOn = (date: string) =>
    hidden.includes('holidays') ? [] : (holidays.data?.[date] ?? [])
  const monthKey = month.format('YYYY-MM')
  const [selected, setSelected] = useState('')
  const counts = { streams: 0, releases: 0, holidays: 0 }
  for (const [date, items] of Object.entries(holidays.data ?? {})) {
    if (date.startsWith(monthKey)) counts.holidays += items.length
  }
  const grouped = new Map<string, Event[]>()
  for (const event of query.data ?? []) {
    const date = formatDateKey(event.starts_at)
    if (date.startsWith(monthKey)) counts[event.kind]++
    if (hidden.includes(event.kind)) continue
    const items = grouped.get(date) ?? []
    items.push(event)
    grouped.set(date, items)
  }
  const change = (value: string) => {
    if (!monthPattern.test(value)) return
    const next = new URLSearchParams(params)
    next.set('month', value)
    setParams(next)
    setSelected('')
  }
  const dayLinks = (date: string) =>
    grouped
      .get(date)
      ?.map((event) => <EventLink event={event} key={event.kind + event.id} />)
  return (
    <div className="min-w-0 flex-1">
      <SectionHeader
        title="Календарь"
        subtitle="Нажмите на дату, чтобы раскрыть события дня"
        stats={(['streams', 'releases', 'holidays'] as const).map((kind) => {
          const { icon: Icon, label } = filters[kind]
          const visible = !hidden.includes(kind)
          return (
            <button
              type="button"
              className="cal-filter"
              data-section={kind}
              key={kind}
              aria-pressed={visible}
              title={visible ? 'Скрыть' : 'Показать'}
              onClick={() => toggle(kind)}
            >
              <Icon size={16} />
              {label}{' '}
              {(kind === 'holidays' ? holidays.isSuccess : query.isSuccess) && (
                <b>{counts[kind]}</b>
              )}
            </button>
          )
        })}
      />
      <div className="p-2 sm:p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1">
            <button
              className="cal-nav"
              aria-label="Предыдущий месяц"
              onClick={() => change(month.subtract(1, 'month').format('YYYY-MM'))}
            >
              <ChevronLeft size={18} />
            </button>
            <h2 className="min-w-36 text-center text-base font-semibold capitalize sm:min-w-44 sm:text-xl">
              {month.format('MMMM YYYY')}
            </h2>
            <button
              className="cal-nav"
              aria-label="Следующий месяц"
              onClick={() => change(month.add(1, 'month').format('YYYY-MM'))}
            >
              <ChevronRight size={18} />
            </button>
          </div>
          <button
            className="cal-nav text-sm"
            onClick={() => change(today.format('YYYY-MM'))}
          >
            Сегодня
          </button>
        </div>
        {query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : (
          <>
            {holidays.isError && !hidden.includes('holidays') && (
              <p role="alert" className="mb-3 text-sm">
                Не удалось загрузить праздники.{' '}
                <button className="underline" onClick={() => void holidays.refetch()}>
                  Повторить
                </button>
              </p>
            )}
            {query.isPending && (
              <p role="status" className="mb-2 text-sm text-[var(--text-muted)]">
                Загрузка событий…
              </p>
            )}
            <div className="cal-grid">
              {weekdays.map((name, i) => (
                <div
                  key={name}
                  className={
                    'py-2 text-center text-xs font-semibold uppercase tracking-wider ' +
                    (i >= 5 ? 'text-[var(--accent)]' : 'text-[var(--text-muted)]')
                  }
                >
                  {name}
                </div>
              ))}
              {Array.from({ length }, (_, i) => {
                const day = first.add(i, 'day')
                const date = day.format('YYYY-MM-DD')
                const current = day.isSame(today, 'day')
                const items = holidaysOn(date)
                const toggleDay = () => setSelected(selected === date ? '' : date)
                const weekEnd =
                  i % 7 === 6 &&
                  selected >= day.subtract(6, 'day').format('YYYY-MM-DD') &&
                  selected <= date
                return (
                  <Fragment key={date}>
                    <div
                      className="cal-day"
                      data-outside={!day.isSame(month, 'month')}
                      data-current={current}
                      data-selected={selected === date}
                    >
                      <button
                        className="cal-date"
                        aria-label={day.format('D MMMM YYYY')}
                        aria-current={current ? 'date' : undefined}
                        aria-expanded={selected === date}
                        onClick={toggleDay}
                      >
                        {day.date()}
                      </button>
                      <div className="cal-entries">
                        {dayLinks(date)}
                        {items.length > 0 && (
                          <button
                            type="button"
                            className="cal-event cal-holiday"
                            data-section="holidays"
                            onClick={toggleDay}
                            aria-expanded={selected === date}
                            aria-label={
                              'Праздники · ' + day.format('D MMMM') + ' · ' + items.length
                            }
                            title={items.map((item) => item.name).join(' · ')}
                          >
                            <PartyPopper size={15} className="shrink-0" aria-hidden />
                            <span className="line-clamp-2 min-w-0 [overflow-wrap:anywhere]">
                              {items[0].name}
                            </span>
                            {items.length > 1 && (
                              <b className="ml-auto shrink-0">+{items.length - 1}</b>
                            )}
                          </button>
                        )}
                      </div>
                    </div>
                    {weekEnd && (
                      <div className="cal-detail">
                        <div className="font-semibold">
                          {dayjs(selected).format('D MMMM')}
                        </div>
                        {dayLinks(selected)}
                        {holidaysOn(selected).map((item, index) => (
                          <div
                            key={index}
                            className="cal-event cal-holiday"
                            data-section="holidays"
                          >
                            <PartyPopper size={16} className="shrink-0" aria-hidden />
                            <div>
                              <strong>{item.name}</strong>
                              {item.desc && <p className="mt-1">{item.desc}</p>}
                            </div>
                          </div>
                        ))}
                        {!grouped.has(selected) &&
                          !holidaysOn(selected).length &&
                          (holidays.isPending || query.isPending
                            ? 'Загрузка…'
                            : 'Нет событий')}
                      </div>
                    )}
                  </Fragment>
                )
              })}
            </div>
          </>
        )}
      </div>
    </div>
  )
}
