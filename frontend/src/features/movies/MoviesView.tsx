import { useCallback, useMemo, useState } from 'react'
import { Pencil, Plus } from 'lucide-react'
import { formatNumber } from '@/lib/format'
import { useAuth } from '@/features/auth/context'
import { SectionHeader } from '@/components/layout/SectionHeader'
import type { EntityColumn } from '@/components/entity/types'
import { Pagination } from '@/components/ui/Pagination'
import { SearchInput } from '@/components/ui/SearchInput'
import { FilterMenu } from '@/components/ui/FilterMenu'
import { ActiveFilters } from '@/components/ui/ActiveFilters'
import { ConfirmDialog } from '@/components/ui/ConfirmDialog'
import { StatChip } from '@/components/ui/StatChip'
import { useOffset, useResetOffsetOn } from '@/hooks/useOffset'
import { useTableSort } from '@/hooks/useTableSort'
import { useUrlListState } from '@/hooks/useUrlListState'
import type { MovieGroupView, MovieView } from '@/api/types'
import { useCreateMovie, useDeleteMovie, useMovieFilters, useMovies, useUpdateMovie } from './useMovies'
import type { MovieInput } from './api'
import { MovieEditModal } from './MovieEditModal'
import { MovieGroupsList } from './MovieGroupsList'

const PAGE_SIZE = 25
export function MoviesView() {
  const { canEdit } = useAuth()
  const [offset, setOffset] = useOffset()
  const { search, setSearch, filters: activeFilters, toggleFilter, clearFilters } = useUrlListState()
  const kind = activeFilters.find((value) => value === 'movie' || value === 'series')
  const tag = activeFilters.find((value) => value !== 'movie' && value !== 'series')
  const [target, setTarget] = useState<MovieView | null | undefined>()
  const [deleteTarget, setDeleteTarget] = useState<MovieView | null>(null)
  const [editMode, setEditMode] = useState(false)
  const filters = useMovieFilters()
  const create = useCreateMovie(); const update = useUpdateMovie(); const remove = useDeleteMovie()

  const toggle = useCallback((value: string) => toggleFilter(value), [toggleFilter])
  const columns = useMemo<EntityColumn<MovieGroupView>[]>(() => [
    { key: 'date', label: 'Дата', sortValue: (m) => m.viewed_at, defaultDir: 'desc', render: () => null },
    { key: 'title', label: 'Название', sortValue: (m) => m.title.toLowerCase(), defaultDir: 'asc', render: () => null },
    { key: 'original', label: 'Оригинальное название', sortValue: (m) => (m.original_title ?? '').toLowerCase(), render: () => null },
    { key: 'year', label: 'Год', sortValue: (m) => m.year ?? 0, render: () => null },
    { key: 'kp', label: 'КП', sortValue: (m) => m.kinopoisk_rating ?? -1, render: () => null },
    { key: 'imdb', label: 'IMDb', sortValue: (m) => m.imdb_rating ?? -1, render: () => null },
    { key: 'recordings', label: 'Записи', render: () => null },
    { key: 'tags', label: 'Теги', render: () => null },
  ], [])

  const { sortKey, sortDir, onSort } = useTableSort([], columns, { key: 'date', dir: 'desc' })
  const query = useMovies({ search: search.trim() || undefined, kind, tag, sort: sortKey, direction: sortDir, limit: PAGE_SIZE, offset })
  useResetOffsetOn(setOffset, [search, kind, tag, sortKey, sortDir])

  const save = (body: MovieInput) => { if (target) update.mutate({ id: target.id, ...body }, { onSuccess: () => setTarget(undefined) }); else create.mutate(body, { onSuccess: () => setTarget(undefined) }) }
  const page = query.data
  return <div className="flex flex-1 flex-col">
    <SectionHeader title="Фильмы" subtitle={page ? `Показано ${formatNumber(page.total)} из ${formatNumber(page.total_all ?? page.total)}` : 'Статистика просмотров'} stats={page ? <><StatChip label="Фильмов" value={formatNumber(page.aggregates?.movie ?? 0)} /><StatChip label="Сериалов" value={formatNumber(page.aggregates?.series ?? 0)} /></> : undefined} action={canEdit ? <><button type="button" onClick={() => setTarget(null)} className="flex items-center gap-1.5 rounded-md bg-[var(--accent)] px-3 py-1.5 text-sm font-medium text-black"><Plus className="h-4 w-4" />Добавить фильм</button><button type="button" onClick={() => setEditMode((value) => !value)} className={editMode ? 'rounded-md bg-[var(--accent)] px-3 py-1.5 text-sm font-medium text-black' : 'rounded-md border border-white/15 px-3 py-1.5 text-sm text-[var(--text-muted)] hover:bg-white/5 hover:text-[var(--text)]'}><Pencil className="mr-1.5 inline h-4 w-4" />Редактировать</button></> : undefined} activeFilters={<ActiveFilters options={[...(filters.data?.kinds ?? []).map((value) => ({ key: value, label: value === 'movie' ? 'Фильм' : 'Сериал' })), ...(filters.data?.tags ?? []).filter((value) => !['Фильм', 'Сериал'].includes(value)).map((value) => ({ key: value, label: value }))]} active={activeFilters} onRemove={toggle} onClear={clearFilters} />}>
      <SearchInput value={search} onChange={setSearch} placeholder="Поиск фильма..." className="w-full sm:w-64" />
      <FilterMenu options={[...(filters.data?.kinds ?? []).map((value) => ({ key: value, label: value === 'movie' ? 'Фильм' : 'Сериал' })), ...(filters.data?.tags ?? []).filter((value) => !['Фильм', 'Сериал'].includes(value)).map((value) => ({ key: value, label: value }))]} active={activeFilters} onToggle={toggle} onClear={clearFilters} />
    </SectionHeader>
    {target !== undefined ? <MovieEditModal movie={target ?? undefined} onClose={() => setTarget(undefined)} onSave={save} busy={create.isPending || update.isPending} /> : null}
    <ConfirmDialog open={deleteTarget !== null} title="Удалить запись?" message={deleteTarget ? `«${deleteTarget.title}» будет удалена без возможности восстановления.` : undefined} onCancel={() => setDeleteTarget(null)} onConfirm={() => { if (deleteTarget) remove.mutate(deleteTarget.id, { onSuccess: () => setDeleteTarget(null) }) }} busy={remove.isPending} />
    <div className="flex-1 overflow-auto p-2 sm:p-4"><MovieGroupsList groups={page?.items ?? []} sortKey={sortKey} sortDir={sortDir} onSort={onSort} kind={kind} tag={tag} onFilter={toggle} canEdit={canEdit} editMode={editMode} onEdit={setTarget} onDelete={setDeleteTarget} />{query.isLoading ? <div className="p-8 text-center text-[var(--text-muted)]">Загрузка…</div> : null}{!query.isLoading && !page?.items.length ? <div className="p-8 text-center text-[var(--text-muted)]">Записей нет</div> : null}<Pagination total={page?.total ?? 0} limit={PAGE_SIZE} offset={offset} onChange={setOffset} /></div>
  </div>
}
