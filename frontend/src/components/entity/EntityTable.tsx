import { ArrowDown, ArrowUp } from 'lucide-react'
import { useNavigate } from 'react-router-dom'

import type { EntityColumn, SortDir } from '@/components/entity/types'
import { cn } from '@/lib/cn'

function cellAlign(align?: 'left' | 'right' | 'center') {
  if (align === 'right') return 'justify-end text-right'
  if (align === 'center') return 'justify-center text-center'
  return ''
}

/** Тонкий вертикальный разделитель между колонками (цветом акцента). */
const DIVIDER = 'border-l [border-color:color-mix(in_srgb,var(--accent)_35%,transparent)]'

/**
 * Таблица-«островник»: общая шапка с колонками (клик — сортировка) и строки
 * во всю ширину, идущие одна под другой.
 */
export function EntityTable<T>({
  columns,
  rows,
  rowKey,
  sortKey,
  sortDir,
  onSort,
  gridTemplate,
  activeFilters = [],
  onFilterToggle,
  rowClassName,
  highlightedRowKey,
  rowTo,
}: {
  columns: EntityColumn<T>[]
  rows: T[]
  rowKey: (row: T) => string | number
  sortKey: string
  sortDir: SortDir
  onSort: (key: string) => void
  gridTemplate: string
  /** Ключи колонок с активным фильтром «ячейка заполнена». */
  activeFilters?: string[]
  /** Переключатель фильтра колонки (клик по её заголовку). */
  onFilterToggle?: (key: string) => void
  /** Доп. классы строки (напр. иная минимальная высота «островка»). */
  rowClassName?: string | ((row: T) => string)
  /** Ключ строки, которую нужно подсветить (например, только что добавленная игра). */
  highlightedRowKey?: string | number | null
  rowTo?: (row: T) => string
}) {
  const navigate = useNavigate()
  const isInteractive = (target: EventTarget | null) =>
    target instanceof Element &&
    Boolean(target.closest('a,button,input,textarea,select,[role="button"]'))

  return (
    <div className="flex flex-col" role="table" aria-label="Таблица данных">
      <div
        role="row"
        className="sticky top-0 z-20 grid gap-x-3 rounded-lg border-[0.5px] border-white/10 bg-[var(--section-bg)] px-4 py-2.5 text-xs tracking-wide text-[#f3f4f6] shadow-md shadow-black/20"
        style={{ gridTemplateColumns: gridTemplate }}
      >
        {columns.map((column, index) => {
          const active = sortKey === column.key
          const sortable = Boolean(column.sortValue)
          const filterable = Boolean(column.filterValue) && Boolean(onFilterToggle)
          const filterActive = activeFilters.includes(column.key)
          const caseClass = column.noUppercase ? 'normal-case' : 'uppercase'
          return (
            <div
              key={column.key}
              role="columnheader"
              aria-sort={sortable ? (active ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none') : undefined}
              className={cn(
                'flex min-w-0 items-center justify-center gap-1 text-center',
                index > 0 && `pl-3 ${DIVIDER}`,
                index === 0 && 'sticky left-0 z-30 bg-[var(--section-bg)]',
              )}
            >
              {sortable ? (
                <button
                  type="button"
                  onClick={() => onSort(column.key)}
                  aria-label={`${column.label}: ${active ? (sortDir === 'asc' ? 'по возрастанию' : 'по убыванию') : 'сортировать'}`}
                  className={cn(
                    'inline-flex items-center gap-1 rounded-sm transition-colors hover:text-[var(--accent)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--accent)] focus-visible:outline-offset-2',
                    active && 'text-[var(--accent)]',
                  )}
                >
                  <span className={cn('truncate', caseClass)} title={column.title}>
                    {column.label}
                  </span>
                  {active ? (
                    sortDir === 'asc' ? (
                      <ArrowUp className="h-3 w-3 shrink-0" />
                    ) : (
                      <ArrowDown className="h-3 w-3 shrink-0" />
                    )
                  ) : null}
                </button>
              ) : filterable ? (
                <button
                  type="button"
                  onClick={() => onFilterToggle?.(column.key)}
                  aria-pressed={filterActive}
                  title="Показать только заполненные"
                  className={cn(
                    'inline-flex min-w-0 items-center rounded-sm transition-colors hover:text-[var(--accent)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--accent)] focus-visible:outline-offset-2',
                    filterActive && 'text-[var(--accent)]',
                  )}
                >
                  <span className={cn('truncate', caseClass)} title={column.title}>
                    {column.label}
                  </span>
                </button>
              ) : (
                <span className={cn('truncate', caseClass)} title={column.title}>
                  {column.label}
                </span>
              )}
            </div>
          )
        })}
      </div>

      <div className="mt-2 flex flex-col gap-2" role="rowgroup">
        {rows.map((row, rowIndex) => {
          const key = rowKey(row)
          const targetUrl = rowTo?.(row)
          const rowClasses =
            typeof rowClassName === 'function' ? rowClassName(row) : rowClassName
          const highlighted =
            highlightedRowKey !== null &&
            highlightedRowKey !== undefined &&
            String(key) === String(highlightedRowKey)
          const clickable = Boolean(targetUrl)
          return (
            <div
              key={key}
              data-row-key={String(key)}
              role="row"
              tabIndex={clickable ? 0 : undefined}
              aria-label={clickable ? 'Открыть запись' : undefined}
              aria-keyshortcuts={clickable ? 'Enter Space' : undefined}
              onClick={
                clickable
                  ? (event) => {
                      if (!isInteractive(event.target) && targetUrl) navigate(targetUrl)
                    }
                  : undefined
              }
              onKeyDown={
                clickable
                  ? (event) => {
                      if (
                        (event.key === 'Enter' || event.key === ' ') &&
                        !isInteractive(event.target)
                      ) {
                        event.preventDefault()
                        if (targetUrl) navigate(targetUrl)
                      }
                    }
                  : undefined
              }
              className={cn(
                'grid min-h-[3.75rem] items-stretch gap-x-3 rounded-xl border-[0.5px] border-[var(--accent)] bg-[var(--card-bg)] px-4 py-3 transition-colors hover:[background:color-mix(in_srgb,var(--card-bg)_88%,var(--accent))]',
                clickable &&
                  'cursor-pointer focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--accent)]',
                rowClasses,
                highlighted &&
                  'ring-2 ring-[var(--accent)] [background:color-mix(in_srgb,var(--card-bg)_85%,var(--accent))]',
              )}
              style={{ gridTemplateColumns: gridTemplate }}
            >
              {columns.map((column, index) => (
                <div
                  key={column.key}
                  role="cell"
                  className={cn(
                    'flex min-w-0 items-center gap-2 text-base text-[#e5e7eb]',
                    index > 0 && `pl-3 ${DIVIDER}`,
                    index === 0 && 'entity-table-sticky-cell sticky left-0 z-10 bg-inherit',
                    cellAlign(column.align),
                    column.className,
                  )}
                >
                  {column.render(row, rowIndex)}
                </div>
              ))}
            </div>
          )
        })}
      </div>
    </div>
  )
}
