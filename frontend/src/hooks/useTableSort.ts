import { useCallback, useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'

import type { EntityColumn, SortDir } from '@/components/entity/types'

export interface SortState {
  key: string
  dir: SortDir
}

/**
 * Сортировка строк таблицы по колонкам.
 * Клик по новой колонке — её `defaultDir` (обычно убывание); повторный клик
 * по той же — переключение направления.
 */
export function useTableSort<T>(
  rows: T[],
  columns: EntityColumn<T>[],
  initial: SortState,
) {
  const [params, setParams] = useSearchParams()
  const requested = params.get('sort')
  const column = columns.find((item) => item.key === requested)
  const sortKey = column?.sortValue ? column.key : initial.key
  const sortDir = column?.sortValue
    ? params.get('direction') === 'asc'
      ? 'asc'
      : 'desc'
    : initial.dir

  const sorted = useMemo(() => {
    const column = columns.find((item) => item.key === sortKey)
    if (!column?.sortValue) return rows
    const { sortValue, tieBreaks } = column
    const factor = sortDir === 'asc' ? 1 : -1
    return [...rows].sort((a, b) => {
      const left = sortValue(a)
      const right = sortValue(b)
      const primary =
        typeof left === 'number' && typeof right === 'number'
          ? left - right
          : String(left).localeCompare(String(right), 'ru')
      if (primary !== 0) return primary * factor
      for (const tieBreak of tieBreaks ?? []) {
        const result = tieBreak(a, b)
        if (result !== 0) return result
      }
      return 0
    })
  }, [rows, columns, sortKey, sortDir])

  const onSort = useCallback(
    (key: string) => {
      const column = columns.find((item) => item.key === key)
      if (!column?.sortValue) return
      const dir =
        sortKey === key
          ? sortDir === 'asc'
            ? 'desc'
            : 'asc'
          : (column.defaultDir ?? 'desc')
      setParams(
        (previous) => {
          const updated = new URLSearchParams(previous)
          updated.set('sort', key)
          updated.set('direction', dir)
          updated.delete('offset')
          return updated
        },
        { replace: true },
      )
    },
    [columns, setParams, sortKey, sortDir],
  )

  return { rows: sorted, sortKey, sortDir, onSort }
}
