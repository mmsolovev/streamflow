import { EntityTable } from '@/components/entity/EntityTable'
import type { EntityColumn, SortDir } from '@/components/entity/types'
import { cn } from '@/lib/cn'
import { useNavigate } from 'react-router-dom'

/**
 * Список сущностей: на широких экранах — таблица-«островки», на узких —
 * карточки (таблица с горизонтальной прокруткой неудобна на телефоне).
 */
export function EntityList<T>({
  columns,
  rows,
  rowKey,
  sortKey,
  sortDir,
  onSort,
  gridTemplate,
  activeFilters = [],
  onFilterToggle,
  highlightedRowKey,
  rowClassName,
  rowTo,
  mobileTitleKey,
  minWidth = '1120px',
}: {
  columns: EntityColumn<T>[]
  rows: T[]
  rowKey: (row: T) => string | number
  sortKey: string
  sortDir: SortDir
  onSort: (key: string) => void
  gridTemplate: string
  activeFilters?: string[]
  onFilterToggle?: (key: string) => void
  highlightedRowKey?: string | number | null
  rowClassName?: string | ((row: T) => string)
  rowTo?: (row: T) => string
  /** Ключ колонки, которая должна быть заголовком карточки на мобильном экране. */
  mobileTitleKey?: string
  /** Минимальная ширина таблицы (горизонтальная прокрутка на узких экранах). */
  minWidth?: string
}) {
  const navigate = useNavigate()
  const isInteractive = (target: EventTarget | null) =>
    target instanceof Element &&
    Boolean(target.closest('a,button,input,textarea,select,[role="button"]'))

  return (
    <>
      {/* Широкие экраны — привычная таблица. */}
      <div className="hidden overflow-x-auto lg:block">
        <div style={{ minWidth }}>
          <EntityTable
            columns={columns}
            rows={rows}
            rowKey={rowKey}
            sortKey={sortKey}
            sortDir={sortDir}
            onSort={onSort}
            activeFilters={activeFilters}
            onFilterToggle={onFilterToggle}
            gridTemplate={gridTemplate}
            highlightedRowKey={highlightedRowKey}
            rowClassName={rowClassName}
            rowTo={rowTo}
          />
        </div>
      </div>

      {/* Узкие экраны — карточки: первая колонка заголовком, остальные — строки. */}
      <ul className="flex flex-col gap-3 lg:hidden">
        {rows.map((row, rowIndex) => {
          const titleColumn = columns.find((column) => column.key === mobileTitleKey) ?? columns[0]
          const restColumns = columns.filter((column) => column.key !== titleColumn.key)
          const targetUrl = rowTo?.(row)
          return (
            <li
              key={rowKey(row)}
              data-row-key={String(rowKey(row))}
              role={targetUrl ? 'link' : undefined}
              tabIndex={targetUrl ? 0 : undefined}
              onClick={
                targetUrl
                  ? (event) => {
                      if (!isInteractive(event.target)) navigate(targetUrl)
                    }
                  : undefined
              }
              onKeyDown={
                targetUrl
                  ? (event) => {
                      if (
                        (event.key === 'Enter' || event.key === ' ') &&
                        !isInteractive(event.target)
                      ) {
                        event.preventDefault()
                        navigate(targetUrl)
                      }
                    }
                  : undefined
              }
              className={cn(
                'min-w-0 overflow-hidden rounded-xl border border-[var(--accent)] bg-[var(--card-bg)] px-3 py-2.5 sm:px-4 sm:py-3',
                targetUrl &&
                  'cursor-pointer focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--accent)]',
                typeof rowClassName === 'function' ? rowClassName(row) : rowClassName,
              )}
            >
              <div className="mb-3 min-w-0 overflow-hidden text-sm font-medium leading-5 text-[var(--text)] sm:text-base">
                {titleColumn.render(row, rowIndex)}
              </div>
              <dl className="flex min-w-0 flex-col">
                {restColumns.map((column) => (
                  <div
                    key={column.key}
                    className="flex min-w-0 flex-col gap-1 border-b border-white/5 py-2 last:border-b-0 sm:flex-row sm:items-baseline sm:justify-between sm:gap-3 sm:py-1.5"
                  >
                    <dt className="shrink-0 text-[11px] uppercase tracking-wide text-[var(--text-muted)] sm:text-xs">
                      {column.label}
                    </dt>
                    <dd className="min-w-0 max-w-full break-words text-left text-sm text-[var(--text)] sm:text-right [&_a]:max-w-full [&_button]:max-w-full">
                      {column.render(row, rowIndex)}
                    </dd>
                  </div>
                ))}
              </dl>
            </li>
          )
        })}
      </ul>
    </>
  )
}
