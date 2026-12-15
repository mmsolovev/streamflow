import { useCallback } from 'react'
import { useSearchParams } from 'react-router-dom'

export function useUrlListState() {
  const [params, setParams] = useSearchParams()
  const search = params.get('search') ?? ''
  const filters = params.getAll('filters')

  const update = useCallback((mutate: (next: URLSearchParams) => void) => {
    setParams((previous) => {
      const next = new URLSearchParams(previous)
      mutate(next)
      next.delete('offset')
      return next
    }, { replace: true })
  }, [setParams])

  const setSearch = useCallback((value: string) => {
    update((next) => {
      if (value.trim()) next.set('search', value)
      else next.delete('search')
    })
  }, [update])

  const toggleFilter = useCallback((key: string) => {
    update((next) => {
      const current = next.getAll('filters')
      next.delete('filters')
      const values = current.includes(key) ? current.filter((item) => item !== key) : [...current, key]
      values.forEach((value) => next.append('filters', value))
    })
  }, [update])

  const clearFilters = useCallback(() => update((next) => next.delete('filters')), [update])
  return { search, setSearch, filters, toggleFilter, clearFilters }
}
