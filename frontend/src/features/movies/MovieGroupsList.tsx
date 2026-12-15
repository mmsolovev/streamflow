import { ArrowDown, ArrowUp, Pencil, Trash2 } from 'lucide-react'
import type { KeyboardEvent, MouseEvent } from 'react'
import { useSearchParams } from 'react-router-dom'

import type { MovieGroupView, MovieView } from '@/api/types'
import type { SortDir } from '@/components/entity/types'
import { cn } from '@/lib/cn'

const GRID = '120px minmax(230px, 1.5fr) minmax(230px, 1.5fr) 80px 80px 80px 96px 200px'
const CELL_DIVIDER = 'border-l pl-3 [border-color:color-mix(in_srgb,var(--accent)_25%,transparent)]'

const HEADERS = [
  { key: 'date', label: 'Дата', sortable: true },
  { key: 'title', label: 'Название', sortable: true },
  { key: 'original', label: 'Оригинальное название', sortable: true },
  { key: 'year', label: 'Год', sortable: true },
  { key: 'kp', label: 'КП', sortable: true },
  { key: 'imdb', label: 'IMDb', sortable: true },
  { key: 'recordings', label: 'Записи', sortable: false },
  { key: 'tags', label: 'Теги', sortable: false },
] as const

function recordingLabel(url: string) {
  if (/boosty\.to/i.test(url)) return { label: 'Boosty', color: 'var(--brand-boosty)' }
  if (/youtube\.com|youtu\.be/i.test(url)) return { label: 'YouTube', color: 'var(--brand-youtube)' }
  if (/twitch\.tv/i.test(url)) return { label: 'Twitch', color: 'var(--brand-twitch)' }
  return { label: 'Запись', color: 'var(--text)' }
}

function episodeCode(episode: MovieView): string {
  if (episode.season_number && episode.episode_number) {
    return `S${String(episode.season_number).padStart(2, '0')}E${String(episode.episode_number).padStart(2, '0')}`
  }
  if (episode.kind === 'series') return 'S01E01'
  return new Date(episode.viewed_at).toLocaleDateString('ru-RU')
}

function episodeRange(group: MovieGroupView): string {
  if (group.kind !== 'series') return 'Фильм'
  const episodes = [...group.episodes].sort((a, b) => (
    (a.season_number ?? 0) - (b.season_number ?? 0)
      || (a.episode_number ?? 0) - (b.episode_number ?? 0)
  ))
  if (!episodes.length) return `${group.episode_count} серий`
  const first = episodeCode(episodes[0])
  const last = episodeCode(episodes[episodes.length - 1])
  return first === last ? first : `${first}–${last}`
}

function formatDate(value: string): string {
  return new Date(value).toLocaleDateString('ru-RU')
}

function TagButtons({
  tags,
  kind,
  tag,
  onFilter,
}: {
  tags: string[]
  kind?: string
  tag?: string
  onFilter: (value: string) => void
}) {
  return (
    <div className="flex min-w-0 flex-wrap gap-1">
      {tags.map((value) => {
        const fixed = value === 'Фильм' || value === 'Сериал'
        const active = (value === 'Фильм' && kind === 'movie') || (value === 'Сериал' && kind === 'series') || (!fixed && tag === value)
        return (
          <button
            key={value}
            type="button"
            onClick={(event) => { event.stopPropagation(); onFilter(value === 'Фильм' ? 'movie' : value === 'Сериал' ? 'series' : value) }}
            className={active ? 'max-w-full truncate rounded bg-[var(--accent)] px-1.5 py-0.5 text-xs text-black' : 'max-w-full truncate rounded border border-white/15 px-1.5 py-0.5 text-xs hover:border-[var(--accent)]'}
            title={value}
          >
            {value}
          </button>
        )
      })}
    </div>
  )
}

function RecordingLinks({ recordings }: { recordings: string[] }) {
  return (
    <div className="flex min-w-0 flex-wrap items-center justify-center gap-x-2 gap-y-1">
      {recordings.map((url) => {
        const source = recordingLabel(url)
        return <a key={url} href={url} target="_blank" rel="noreferrer" className="font-social hover:opacity-80" style={{ color: source.color }} title={url}>{source.label}</a>
      })}
    </div>
  )
}

function RecordingSummary({ group }: { group: MovieGroupView }) {
  if (!group.recordings.length) return <span className="text-[var(--text-muted)]">—</span>
  return <span className="text-xs text-[var(--text-muted)]" title={`${group.recordings.length} записей`}>{group.recordings.length} записей</span>
}

function isInteractiveTarget(target: EventTarget | null): boolean {
  return target instanceof Element && Boolean(target.closest('a,button,input,textarea,select'))
}

function MovieActions({
  movie,
  onEdit,
  onDelete,
}: {
  movie: MovieView
  onEdit: (movie: MovieView) => void
  onDelete: (movie: MovieView) => void
}) {
  return (
    <div className="ml-auto flex shrink-0 items-center gap-0.5">
      <button
        type="button"
        onClick={(event) => { event.stopPropagation(); onEdit(movie) }}
        className="flex h-8 w-8 items-center justify-center rounded-md text-[var(--text-muted)] hover:bg-white/5 hover:text-[var(--accent)]"
        title="Редактировать фильм"
        aria-label="Редактировать фильм"
      >
        <Pencil className="h-3.5 w-3.5" />
      </button>
      <button
        type="button"
        onClick={(event) => { event.stopPropagation(); onDelete(movie) }}
        className="flex h-8 w-8 items-center justify-center rounded-md text-[var(--text-muted)] hover:bg-white/5 hover:text-red-400"
        title="Удалить фильм"
        aria-label="Удалить фильм"
      >
        <Trash2 className="h-3.5 w-3.5" />
      </button>
    </div>
  )
}

function EpisodeRows({
  group,
  canEdit,
  editMode,
  kind,
  tag,
  onEdit,
  onDelete,
  onFilter,
  onCollapse,
}: {
  group: MovieGroupView
  canEdit: boolean
  editMode: boolean
  kind?: string
  tag?: string
  onEdit: (movie: MovieView) => void
  onDelete: (movie: MovieView) => void
  onFilter: (value: string) => void
  onCollapse: () => void
}) {
  const collapseOnClick = (event: MouseEvent<HTMLDivElement>) => {
    if (!isInteractiveTarget(event.target)) onCollapse()
  }
  const collapseOnKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if ((event.key === 'Enter' || event.key === ' ') && !isInteractiveTarget(event.target)) {
      event.preventDefault()
      onCollapse()
    }
  }
  return (
    <div className="mt-1 space-y-1.5 border-l-2 border-[var(--accent)]/40 pl-2 sm:pl-3">
      {group.episodes.map((episode) => (
        <div key={episode.id} role="row" aria-label={`Серия ${episode.title}`} tabIndex={0} onClick={collapseOnClick} onKeyDown={collapseOnKeyDown} className="hidden min-h-[3.5rem] cursor-pointer items-center gap-x-3 rounded-lg border border-white/10 bg-black/10 px-3 py-2 transition-colors hover:[background:color-mix(in_srgb,var(--card-bg)_88%,var(--accent))] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--accent)] lg:grid" style={{ gridTemplateColumns: GRID }}>
          <div role="cell" className="text-center text-sm text-[var(--text-muted)]">{formatDate(episode.viewed_at)}</div>
          <div role="cell" className={cn('min-w-0 text-center', CELL_DIVIDER)}>
            <div className="truncate font-medium text-[var(--text)]" title={group.title}>{group.title}</div>
            <div className="truncate text-xs text-[var(--text-muted)]" title={episode.title}>{episodeCode(episode)} · {episode.title}</div>
          </div>
          <div role="cell" className={cn('min-w-0 truncate text-center text-sm text-[var(--text)]', CELL_DIVIDER)} title={episode.original_title ?? ''}>{episode.original_title || '—'}</div>
          <div role="cell" className={cn('text-center text-sm', CELL_DIVIDER)}>{episode.year ?? '—'}</div>
          <div role="cell" className={cn('text-center text-sm', CELL_DIVIDER)}>{episode.kinopoisk_rating?.toFixed(1) ?? '—'}</div>
          <div role="cell" className={cn('text-center text-sm', CELL_DIVIDER)}>{episode.imdb_rating?.toFixed(2) ?? '—'}</div>
          <div role="cell" className={cn('min-w-0 text-center', CELL_DIVIDER)}><RecordingLinks recordings={episode.recordings} /></div>
          <div role="cell" className={cn('flex min-w-0 items-center gap-1', CELL_DIVIDER)}>
            <TagButtons tags={episode.tags} kind={kind} tag={tag} onFilter={onFilter} />
            {canEdit && editMode ? (
              <div className="ml-auto flex shrink-0 items-center gap-0.5">
                <button type="button" onClick={() => onEdit(episode)} className="flex h-8 w-8 items-center justify-center rounded-md text-[var(--text-muted)] hover:bg-white/5 hover:text-[var(--accent)]" title="Редактировать серию" aria-label="Редактировать серию"><Pencil className="h-3.5 w-3.5" /></button>
                <button type="button" onClick={() => onDelete(episode)} className="flex h-8 w-8 items-center justify-center rounded-md text-[var(--text-muted)] hover:bg-white/5 hover:text-red-400" title="Удалить серию" aria-label="Удалить серию"><Trash2 className="h-3.5 w-3.5" /></button>
              </div>
            ) : null}
          </div>
        </div>
      ))}
      <div className="space-y-2 lg:hidden">
        {group.episodes.map((episode) => (
          <div key={episode.id} role="button" tabIndex={0} onClick={collapseOnClick} onKeyDown={collapseOnKeyDown} className="min-w-0 cursor-pointer rounded-lg border border-white/10 bg-black/10 p-2.5 transition-colors hover:[background:color-mix(in_srgb,var(--card-bg)_88%,var(--accent))]">
            <div className="flex min-w-0 items-start gap-2">
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-medium text-[var(--text)]" title={group.title}>{group.title}</div>
                <div className="mt-0.5 truncate text-xs text-[var(--text-muted)]" title={episode.title}>{episodeCode(episode)} · {episode.title}</div>
              </div>
              {canEdit && editMode ? (
                <div className="flex shrink-0 items-center gap-0.5">
                  <button type="button" onClick={() => onEdit(episode)} className="flex h-8 w-8 items-center justify-center rounded-md text-[var(--text-muted)] hover:bg-white/5 hover:text-[var(--accent)]" title="Редактировать серию" aria-label="Редактировать серию"><Pencil className="h-3.5 w-3.5" /></button>
                  <button type="button" onClick={() => onDelete(episode)} className="flex h-8 w-8 items-center justify-center rounded-md text-[var(--text-muted)] hover:bg-white/5 hover:text-red-400" title="Удалить серию" aria-label="Удалить серию"><Trash2 className="h-3.5 w-3.5" /></button>
                </div>
              ) : null}
            </div>
            <div className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 border-t border-white/10 pt-2 text-xs text-[var(--text-muted)]">
              <span>Дата: <b className="font-normal text-[var(--text)]">{formatDate(episode.viewed_at)}</b></span>
              <span>Год: <b className="font-normal text-[var(--text)]">{episode.year ?? '—'}</b></span>
              <span>КП: <b className="font-normal text-[var(--text)]">{episode.kinopoisk_rating?.toFixed(1) ?? '—'}</b></span>
              <span>IMDb: <b className="font-normal text-[var(--text)]">{episode.imdb_rating?.toFixed(2) ?? '—'}</b></span>
            </div>
            <div className="mt-2 flex min-w-0 flex-wrap items-center gap-2 border-t border-white/10 pt-2 text-xs"><RecordingLinks recordings={episode.recordings} /><TagButtons tags={episode.tags} kind={kind} tag={tag} onFilter={onFilter} /></div>
          </div>
        ))}
      </div>
    </div>
  )
}

export function MovieGroupsList({
  groups,
  sortKey,
  sortDir,
  onSort,
  kind,
  tag,
  onFilter,
  canEdit,
  editMode,
  onEdit,
  onDelete,
}: {
  groups: MovieGroupView[]
  sortKey: string
  sortDir: SortDir
  onSort: (key: string) => void
  kind?: string
  tag?: string
  onFilter: (value: string) => void
  canEdit: boolean
  editMode: boolean
  onEdit: (movie: MovieView) => void
  onDelete: (movie: MovieView) => void
}) {
  const [searchParams, setSearchParams] = useSearchParams()
  const expandedGroups = new Set(searchParams.getAll('movie_group'))

  const toggleGroup = (groupKey: string) => {
    setSearchParams((previous) => {
      const next = new URLSearchParams(previous)
      const keys = next.getAll('movie_group')
      next.delete('movie_group')
      const expanded = keys.includes(groupKey)
      for (const key of keys) if (key !== groupKey) next.append('movie_group', key)
      if (!expanded) next.append('movie_group', groupKey)
      return next
    }, { replace: true })
  }

  const renderGroupTitle = (group: MovieGroupView) => {
    if (group.kind !== 'series') {
      return <span className="block min-w-0 truncate text-center font-medium" title={group.title}>{group.title}</span>
    }
    return (
      <span className="block min-w-0 text-center">
        <span className="block truncate font-medium" title={group.title}>{group.title}</span>
        <span className="block truncate text-xs font-normal text-[var(--text-muted)]">{episodeRange(group)}</span>
      </span>
    )
  }

  return (
    <>
      <div className="hidden overflow-x-auto lg:block">
        <div style={{ minWidth: '1120px' }}>
          <div role="table" aria-label="Таблица фильмов" className="flex flex-col">
          <div role="row" className="sticky top-0 z-20 grid gap-x-3 rounded-lg border-[0.5px] border-white/10 bg-[var(--section-bg)] px-4 py-2.5 text-xs tracking-wide text-[#f3f4f6] shadow-md shadow-black/20" style={{ gridTemplateColumns: GRID }}>
            {HEADERS.map((header, index) => {
              const active = sortKey === header.key
              return <div key={header.key} role="columnheader" aria-sort={header.sortable ? (active ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none') : undefined} className={cn('flex min-w-0 items-center justify-center gap-1 text-center', index > 0 && 'border-l pl-3 [border-color:color-mix(in_srgb,var(--accent)_35%,transparent)]', index === 0 && 'sticky left-0 z-30 bg-[var(--section-bg)]')}>
                {header.sortable ? <button type="button" onClick={() => onSort(header.key)} aria-label={`${header.label}: ${active ? (sortDir === 'asc' ? 'по возрастанию' : 'по убыванию') : 'сортировать'}`} className={cn('inline-flex items-center gap-1 rounded-sm transition-colors hover:text-[var(--accent)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--accent)] focus-visible:outline-offset-2', active && 'text-[var(--accent)]')}><span className="truncate uppercase" title={header.label}>{header.label}</span>{active ? (sortDir === 'asc' ? <ArrowUp className="h-3 w-3 shrink-0" /> : <ArrowDown className="h-3 w-3 shrink-0" />) : null}</button> : <span className="truncate uppercase" title={header.label}>{header.label}</span>}
              </div>
            })}
          </div>
          <div className="mt-2 space-y-2" role="rowgroup">
            {groups.map((group) => {
              const isSeries = group.kind === 'series'
              const expanded = isSeries && expandedGroups.has(group.group_key)
              const toggleFromRow = (event: MouseEvent<HTMLDivElement>) => {
                if (isSeries && !isInteractiveTarget(event.target)) toggleGroup(group.group_key)
              }
              const toggleFromKeyboard = (event: KeyboardEvent<HTMLDivElement>) => {
                if (isSeries && (event.key === 'Enter' || event.key === ' ') && !isInteractiveTarget(event.target)) {
                  event.preventDefault()
                  toggleGroup(group.group_key)
                }
              }
              return (
              <div key={group.group_key}>
                <div className={cn(isSeries ? 'relative pb-2' : 'relative')}>
                  <div className="relative">
                    {isSeries ? <><span aria-hidden className="absolute inset-x-2 -bottom-1 top-1 rounded-xl border border-[var(--accent)]/45 bg-[var(--card-bg)]" /><span aria-hidden className="absolute inset-x-1 -bottom-0.5 top-1.5 rounded-xl border border-[var(--accent)]/30 bg-[var(--card-bg)]" /></> : null}
                    <div role="row" aria-label={isSeries ? `Раскрыть сериал ${group.title}` : group.title} tabIndex={isSeries ? 0 : undefined} onClick={toggleFromRow} onKeyDown={toggleFromKeyboard} aria-expanded={isSeries ? expanded : undefined} className={cn('relative z-10 grid min-h-[3.75rem] items-center gap-x-3 rounded-xl border-[0.5px] border-[var(--accent)] bg-[var(--card-bg)] px-4 py-3 transition-colors hover:[background:color-mix(in_srgb,var(--card-bg)_88%,var(--accent))]', isSeries && 'cursor-pointer focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--accent)]', expanded && 'rounded-b-md')} style={{ gridTemplateColumns: GRID }}>
                      <div role="cell" className="text-center text-sm">{formatDate(group.viewed_at)}</div>
                      <div role="cell" className={cn('min-w-0', CELL_DIVIDER)}>{renderGroupTitle(group)}</div>
                      <div role="cell" className={cn('min-w-0 truncate text-center text-sm', CELL_DIVIDER)} title={group.original_title ?? ''}>{group.original_title || '—'}</div>
                      <div role="cell" className={cn('text-center text-sm', CELL_DIVIDER)}>{group.year ?? '—'}</div>
                      <div role="cell" className={cn('text-center text-sm', CELL_DIVIDER)}>{group.kinopoisk_rating?.toFixed(1) ?? '—'}</div>
                      <div role="cell" className={cn('text-center text-sm', CELL_DIVIDER)}>{group.imdb_rating?.toFixed(2) ?? '—'}</div>
                      <div role="cell" className={cn('min-w-0 text-center', CELL_DIVIDER)}>{isSeries ? <RecordingSummary group={group} /> : <RecordingLinks recordings={group.recordings} />}</div>
                      <div role="cell" className={cn('flex min-w-0 items-center gap-1', CELL_DIVIDER)}>
                        <TagButtons tags={group.tags} kind={kind} tag={tag} onFilter={onFilter} />
                        {canEdit && editMode && !isSeries && group.episodes[0] ? <MovieActions movie={group.episodes[0]} onEdit={onEdit} onDelete={onDelete} /> : null}
                      </div>
                    </div>
                  </div>
                  {expanded ? <EpisodeRows group={group} canEdit={canEdit} editMode={editMode} kind={kind} tag={tag} onEdit={onEdit} onDelete={onDelete} onFilter={onFilter} onCollapse={() => toggleGroup(group.group_key)} /> : null}
              </div>
              </div>
              )
            })}
          </div>
          </div>
        </div>
      </div>

      <ul className="flex flex-col gap-3 lg:hidden">
        {groups.map((group) => {
          const isSeries = group.kind === 'series'
          const expanded = isSeries && expandedGroups.has(group.group_key)
          const toggleFromRow = (event: MouseEvent<HTMLDivElement>) => {
            if (isSeries && !isInteractiveTarget(event.target)) toggleGroup(group.group_key)
          }
          const toggleFromKeyboard = (event: KeyboardEvent<HTMLDivElement>) => {
            if (isSeries && (event.key === 'Enter' || event.key === ' ') && !isInteractiveTarget(event.target)) {
              event.preventDefault()
              toggleGroup(group.group_key)
            }
          }
          return <li key={group.group_key} className="min-w-0 overflow-hidden rounded-xl border border-[var(--accent)] bg-[var(--card-bg)] p-3 transition-colors hover:[background:color-mix(in_srgb,var(--card-bg)_88%,var(--accent))]">
            <div className={cn(isSeries ? 'relative pb-2' : 'relative')}>
              {isSeries ? <><span aria-hidden className="absolute inset-x-2 -bottom-1 top-1 rounded-xl border border-[var(--accent)]/45 bg-[var(--card-bg)]" /><span aria-hidden className="absolute inset-x-1 -bottom-0.5 top-1.5 rounded-xl border border-[var(--accent)]/30 bg-[var(--card-bg)]" /></> : null}
              <div role={isSeries ? 'button' : undefined} tabIndex={isSeries ? 0 : undefined} onClick={toggleFromRow} onKeyDown={toggleFromKeyboard} aria-expanded={isSeries ? expanded : undefined} className={cn('relative z-10 flex min-w-0 w-full items-center gap-2 rounded-lg bg-[var(--card-bg)] text-left', isSeries && 'cursor-pointer')}>
                <span className="min-w-0 flex-1 text-center"><span className="block truncate text-sm font-medium text-[var(--text)]">{group.title}</span><span className="block truncate text-xs text-[var(--text-muted)]">{episodeRange(group)}</span></span>
                <span className="shrink-0 text-xs text-[var(--text-muted)]">{isSeries ? `${group.episode_count} сер.` : 'Фильм'}</span>
                {!isSeries && canEdit && editMode && group.episodes[0] ? <MovieActions movie={group.episodes[0]} onEdit={onEdit} onDelete={onDelete} /> : null}
              </div>
            </div>
            {!expanded ? <div className="mt-3 flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2 border-t border-white/10 pt-2 text-xs"><span>{formatDate(group.viewed_at)}</span>{isSeries ? <RecordingSummary group={group} /> : <RecordingLinks recordings={group.recordings} />}<TagButtons tags={group.tags} kind={kind} tag={tag} onFilter={onFilter} /></div> : null}
            {expanded ? <div className="mt-3"><EpisodeRows group={group} canEdit={canEdit} editMode={editMode} kind={kind} tag={tag} onEdit={onEdit} onDelete={onDelete} onFilter={onFilter} onCollapse={() => toggleGroup(group.group_key)} /></div> : null}
          </li>
        })}
      </ul>
    </>
  )
}
