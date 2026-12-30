import { UserName } from '@/components/entity/UserName'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { useQueryClient } from '@tanstack/react-query'

import type { CurrentStreamView, StreamParticipant, StreamView } from '@/api/types'
import { DateCell } from '@/components/entity/DateCell'
import { EntityList } from '@/components/entity/EntityList'
import { GameCoverStrip } from '@/components/entity/GameCoverStrip'
import { ParticipantsCell } from '@/components/entity/ParticipantsCell'
import { TagsCell } from '@/components/entity/TagsCell'
import { StreamTagsEditButton, StreamTagsEditModal } from '@/features/streams/StreamTagsEditModal'
import { TAGS_COLUMN_WIDTH, type EntityColumn } from '@/components/entity/types'
import { SectionHeader } from '@/components/layout/SectionHeader'
import { ConfirmDialog } from '@/components/ui/ConfirmDialog'
import { DatePickerMenu } from '@/components/ui/DatePickerMenu'
import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { FilterMenu } from '@/components/ui/FilterMenu'
import { ActiveFilters } from '@/components/ui/ActiveFilters'
import type { FilterOption } from '@/components/ui/FilterMenu'
import { Pagination } from '@/components/ui/Pagination'
import { SearchInput } from '@/components/ui/SearchInput'
import { TableSkeleton } from '@/components/ui/Skeleton'
import { StatChip } from '@/components/ui/StatChip'
import { useAuth } from '@/features/auth/context'
import { useGamesCovers } from '@/features/games/useGames'
import { AddParticipantModal } from '@/features/streams/AddParticipantModal'
import {
  useDeleteStreamParticipant,
  useCurrentStream,
  useStreamsFilterOptions,
  useStreamsList,
} from '@/features/streams/useStreams'
import { AddRecommendation } from '@/features/recommendations/AddRecommendation'
import { useDebouncedValue } from '@/hooks/useDebouncedValue'
import { useFocusGameRow } from '@/hooks/useFocusGameRow'
import { useOffset, useResetOffsetOn } from '@/hooks/useOffset'
import { useTableSort } from '@/hooks/useTableSort'
import { useUrlListState } from '@/hooks/useUrlListState'
import { formatDateNumeric, formatHoursMinutes, formatNumber } from '@/lib/format'
import { normalizeGameName } from '@/lib/games'
import { buildTagFilterEntries, streamTagGroups } from '@/lib/tags'

const PAGE_SIZE = 24

const GRID = `120px minmax(192px, 2.66fr) minmax(342px, 2.12fr) 148px 80px 80px minmax(144px, 1.12fr) ${TAGS_COLUMN_WIDTH}`

const tagKey = (value: string) => `tag:${value}`
const participantKey = (login: string) => `participant:${login.trim().toLowerCase()}`

interface ParticipantActions {
  canEdit: boolean
  deletingUserId: number | null
  onDelete: (stream: StreamView, participant: StreamParticipant) => void
  onAdd: (stream: StreamView) => void
}

type StreamTableItem = StreamView & { live?: CurrentStreamView }

function LiveMentionParticipants({
  logins,
  displayNames,
}: {
  logins: CurrentStreamView['mentioned_logins']
  displayNames: CurrentStreamView['mentioned_display_names']
}) {
  if (logins.length === 0) return null
  const participants = logins
    .map((login) => {
      const normalizedLogin = login.toLowerCase()
      return { login: normalizedLogin, name: displayNames?.[normalizedLogin] || login }
    })
    .sort(
      (left, right) =>
        left.name.length - right.name.length || left.name.localeCompare(right.name, 'ru'),
    )
  return (
    <span className="flex w-full min-w-0 flex-wrap items-center gap-1">
      {participants.map(({ login, name }) => (
        <a
          key={login}
          href={`https://www.twitch.tv/${login}`}
          target="_blank"
          rel="noreferrer"
          title={`Открыть Twitch: ${name}`}
          className="max-w-[min(100%,8rem)] shrink-0 truncate rounded-full bg-white/10 px-1.5 py-0.5 text-xs text-[var(--text)] transition-colors hover:bg-white/20"
        >
          <UserName login={login}>{name}</UserName>
        </a>
      ))}
    </span>
  )
}

function makeColumns(
  activeTags: string[],
  onTagClick: (value: string) => void,
  activeParticipantLogins: string[],
  onParticipantClick: (login: string) => void,
  gamesByName: Map<string, import('@/lib/games').GameRef>,
  participantActions: ParticipantActions,
  tagActions: { editMode: boolean; onEdit: (streamId: number, streamTitle: string) => void },
): EntityColumn<StreamTableItem>[] {
  return [
    {
      key: 'date',
      label: 'Дата стрима',
      defaultDir: 'desc',
      align: 'center',
      sortValue: (stream) => stream.started_at,
      render: (stream) => <DateCell iso={stream.started_at} withTime />,
    },
    {
      key: 'title',
      label: 'Название',
      sortValue: (stream) => stream.title.toLowerCase(),
      defaultDir: 'asc',
      render: (stream) =>
        stream.live ? (
          <span className="flex min-w-0 items-center gap-2" title={stream.title}>
            <span className="shrink-0 rounded-full bg-red-500/20 px-1.5 py-0.5 text-[10px] font-bold tracking-wide text-red-300">
              LIVE
            </span>
            <span className="break-words leading-snug">{stream.title}</span>
          </span>
        ) : (
          <span className="break-words leading-snug" title={stream.title}>
            {stream.title}
          </span>
        ),
    },
    {
      key: 'games',
      label: 'Игры',
      // Сортировка — по количеству игр на стриме.
      sortValue: (stream) => stream.games.length,
      defaultDir: 'desc',
      render: (stream) => (
        <GameCoverStrip names={stream.games} gamesByName={gamesByName} />
      ),
    },
    {
      key: 'duration',
      label: 'Длительность',
      align: 'center',
      sortValue: (stream) =>
        stream.duration_minutes ?? Math.round(stream.duration_hours * 60),
      render: (stream) => {
        const minutes =
          stream.duration_minutes ?? Math.round(stream.duration_hours * 60)
        return minutes > 0 ? formatHoursMinutes(minutes) : null
      },
    },
    {
      key: 'vod',
      label: 'Записи',
      align: 'center',
      filterValue: (stream) =>
        Boolean(stream.vod_urls?.length || stream.vod_url),
      render: (stream) => {
        const vodUrls = stream.vod_urls?.length
          ? stream.vod_urls
          : stream.vod_url
            ? [stream.vod_url]
            : []
        return stream.live ? (
          <a
            href={stream.live.channel_url}
            target="_blank"
            rel="noreferrer"
            title="Открыть канал Twitch"
            className="font-social text-[var(--brand-twitch)] transition-opacity hover:opacity-80"
          >
            Twitch
          </a>
        ) : vodUrls.length ? (
          <span className="flex flex-wrap items-center justify-center gap-x-2 gap-y-1">
            {vodUrls.map((url) => (
              <a
                key={url}
                href={url}
                target="_blank"
                rel="noreferrer"
                className="font-social text-[#994cff] transition-opacity hover:opacity-80"
              >
                Twitch
              </a>
            ))}
          </span>
        ) : (
          null
        )
      },
    },
    {
      key: 'clips',
      label: 'Клипы',
      align: 'center',
      render: (stream) => (
        <Link
          to={`/tabula/clips?period=all&filters=stream%3A${stream.id}`}
          className="font-social text-[var(--brand-twitch)] transition-opacity hover:opacity-80"
        >
          Clips
        </Link>
      ),
    },
    {
      key: 'participants',
      label: 'Участники',
      sortValue: (stream) => stream.participants.length,
      filterValue: (stream) => stream.participants.length > 0,
      defaultDir: 'desc',
      render: (stream) =>
        stream.live ? (
          <LiveMentionParticipants
            logins={stream.live.mentioned_logins}
            displayNames={stream.live.mentioned_display_names}
          />
        ) : (
          <ParticipantsCell
            participants={stream.participants}
            activeLogins={activeParticipantLogins}
            onLoginClick={onParticipantClick}
            canEdit={participantActions.canEdit}
            deletingUserId={participantActions.deletingUserId}
            onDelete={(participant) => participantActions.onDelete(stream, participant)}
            onAdd={() => participantActions.onAdd(stream)}
          />
        ),
    },
    {
      key: 'tags',
      label: 'Теги',
      className: 'text-sm',
      render: (stream) => (
        <span className="flex min-w-0 flex-wrap items-center gap-1">
          <TagsCell groups={streamTagGroups(stream.tags)} activeTags={activeTags} onTagClick={onTagClick} />
          {tagActions.editMode ? <StreamTagsEditButton onClick={() => tagActions.onEdit(stream.id, stream.title)} gameName={stream.title} /> : null}
        </span>
      ),
    },
  ]
}

export function StreamsView() {
  const { canEdit } = useAuth()
  const queryClient = useQueryClient()
  const gamesQuery = useGamesCovers()
  const currentStreamQuery = useCurrentStream()
  const previousCurrentStreamId = useRef<number | null | undefined>(undefined)
  const deleteMutation = useDeleteStreamParticipant()
  const [offset, setOffset] = useOffset()
  const [searchParams, setSearchParams] = useSearchParams()

  const { search, setSearch, filters: activeFilters, toggleFilter, clearFilters } = useUrlListState()
  const debouncedSearch = useDebouncedValue(search)
  const date = searchParams.get('date') ?? ''
  const streamIdParam = Number(searchParams.get('stream_id'))
  const streamId =
    Number.isInteger(streamIdParam) && streamIdParam > 0 ? streamIdParam : undefined

  const setDate = useCallback((value: string) => {
    setSearchParams((previous) => {
      const next = new URLSearchParams(previous)
      if (value) next.set('date', value)
      else next.delete('date')
      next.delete('offset')
      return next
    }, { replace: true })
  }, [setSearchParams])
  const [editMode, setEditMode] = useState(false)
  const [tagsTarget, setTagsTarget] = useState<{ id: number; name: string } | null>(null)
  const [confirmTarget, setConfirmTarget] = useState<{
    stream: StreamView
    participant: StreamParticipant
  } | null>(null)
  const [addTarget, setAddTarget] = useState<StreamView | null>(null)

  const activeTags = useMemo(
    () =>
      activeFilters.filter((key) => key.startsWith('tag:')).map((key) => key.slice(4)),
    [activeFilters],
  )

  const activeParticipantLogins = useMemo(
    () =>
      activeFilters
        .filter((key) => key.startsWith('participant:'))
        .map((key) => key.slice('participant:'.length)),
    [activeFilters],
  )

  const gamesByName = useMemo(() => {
    const map = new Map<string, import('@/lib/games').GameRef>()
    for (const game of gamesQuery.data ?? []) {
      map.set(normalizeGameName(game.name), {
        id: game.id,
        coverUrl: game.cover_url ?? null,
      })
    }
    return map
  }, [gamesQuery.data])

  const columns = useMemo(
    () =>
      makeColumns(
        activeTags,
        (value) => toggleFilter(tagKey(value)),
        activeParticipantLogins,
        (login) => toggleFilter(participantKey(login)),
        gamesByName,
        {
          canEdit: editMode,
          deletingUserId: deleteMutation.isPending
            ? (deleteMutation.variables?.userId ?? null)
            : null,
          onDelete: (stream, participant) =>
            setConfirmTarget({ stream, participant }),
          onAdd: (stream) => setAddTarget(stream),
        },
        { editMode, onEdit: (id, name) => setTagsTarget({ id, name }) },
      ),
    [
      activeTags,
      activeParticipantLogins,
      toggleFilter,
      gamesByName,
      editMode,
      deleteMutation,
    ],
  )

  const { sortKey, sortDir, onSort } = useTableSort([], columns, {
    key: 'date',
    dir: 'desc',
  })

  const onSortWithParticipantFilter = useCallback(
    (key: string) => {
      onSort(key)
      if (key === 'participants' && !activeFilters.includes('participants')) {
        toggleFilter('participants')
      }
    },
    [activeFilters, onSort, toggleFilter],
  )

  // Сортировка, поиск, фильтры и пагинация — на сервере.
  const query = useStreamsList({
    search: debouncedSearch.trim() || undefined,
    sort: sortKey,
    direction: sortDir,
    filters: activeFilters,
    date: date || undefined,
    stream_id: streamId,
    limit: PAGE_SIZE,
    offset,
  })

  const options = useStreamsFilterOptions()

  const filters = useMemo<FilterOption[]>(() => {
    const columnFilters = columns
      .filter((column) => column.filterValue)
      .map((column) => ({ key: column.key, label: column.label }))
    const tagFilters = buildTagFilterEntries(options.data?.tags ?? [], new Set()).map(
      (entry) => ({
        key: tagKey(entry.value),
        label: entry.label,
      }),
    )
    const participantFilters = (options.data?.participants ?? []).map((entry) => ({
      key: participantKey(entry.login),
      label: `Участник: ${entry.label}`,
    }))
    return [...columnFilters, ...tagFilters, ...participantFilters]
  }, [columns, options.data])

  const dateOptions = options.data?.dates ?? []

  const pageItems = query.data?.items ?? []
  const liveRow = useMemo<StreamTableItem | null>(() => {
    const current = currentStreamQuery.data
    if (!current) return null
    return {
      id: current.id,
      started_at: current.started_at,
      ended_at: null,
      duration_minutes: current.duration_minutes,
      duration_hours: Math.round((current.duration_minutes / 60) * 10) / 10,
      title: current.title,
      games: current.games,
      tags: [],
      participants: [],
      vod_url: null,
      vod_urls: [],
      avg_viewers: null,
      max_viewers: null,
      live: current,
    }
  }, [currentStreamQuery.data])
  useEffect(() => {
    if (!currentStreamQuery.isFetched) return
    const currentId = currentStreamQuery.data?.id ?? null
    const previousId = previousCurrentStreamId.current
    previousCurrentStreamId.current = currentId
    if (previousId === undefined || previousId !== currentId) {
      void queryClient.invalidateQueries({ queryKey: ['streams', 'list'] })
    }
  }, [currentStreamQuery.data?.id, currentStreamQuery.isFetched, queryClient])
  const showLiveRow = Boolean(
    liveRow && (streamId === undefined || streamId === liveRow.id),
  )
  const displayRows: StreamTableItem[] = showLiveRow && liveRow
    ? [liveRow, ...pageItems]
    : pageItems
  const total = query.data?.total ?? 0
  const totalAll = query.data?.total_all ?? 0
  const aggregates = query.data?.aggregates

  useResetOffsetOn(
    setOffset,
    [debouncedSearch, date, streamId, activeFilters, sortKey, sortDir],
  )

  const { highlightId } = useFocusGameRow({
    rows: pageItems,
    pageSize: PAGE_SIZE,
    offset,
    setOffset,
  })

  return (
    <div className="flex flex-1 flex-col">
      <SectionHeader
        title="Стримы"
        titleAction={streamId && <Link className="text-sm text-[var(--accent)] hover:underline" to="/tabula/streams">Все стримы</Link>}
        subtitle={
          query.isSuccess
            ? `Показано ${formatNumber(total)} из ${formatNumber(totalAll)}`
            : 'Раздел статистики'
        }
        stats={
          query.isSuccess ? (
            <>
              <StatChip label="Всего" value={formatNumber(totalAll)} />
              <StatChip
                label="С записью"
                value={formatNumber(aggregates?.with_vod ?? 0)}
              />
              <StatChip
                label="Всего часов"
                value={formatHoursMinutes(aggregates?.total_minutes ?? 0)}
              />
            </>
          ) : undefined
        }
        hint={
          <>
            Команда бота:{' '}
            <span className="font-social text-[var(--accent)]">
              !стримы [дата ДД.ММ.ГГ]
            </span>{' '}
            — написать в чат Twitch для получения краткой информации о стриме
          </>
        }
        action={
          <>
            <AddRecommendation />
            {canEdit ? (
              <button
                type="button"
                onClick={() => setEditMode((value) => !value)}
                className={
                  editMode
                    ? 'rounded-md bg-[var(--accent)] px-3 py-1.5 text-sm font-medium text-black transition-opacity hover:opacity-90'
                    : 'rounded-md border border-white/15 px-3 py-1.5 text-sm text-[var(--text-muted)] transition-colors hover:bg-white/5 hover:text-[var(--text)]'
                }
              >
                Редактировать
              </button>
            ) : null}
          </>
        }
        activeFilters={<ActiveFilters options={filters} active={activeFilters} onRemove={toggleFilter} onClear={clearFilters} />}
      >
        <SearchInput
          value={search}
          onChange={setSearch}
          placeholder="Поиск по названию/игре/дате..."
          className="w-full sm:w-80"
        />
        <DatePickerMenu value={date} dates={dateOptions} onChange={setDate} />
        <FilterMenu
          options={filters}
          active={activeFilters}
          onToggle={toggleFilter}
          onClear={clearFilters}
        />
      </SectionHeader>

      {tagsTarget ? <StreamTagsEditModal streamId={tagsTarget.id} streamTitle={tagsTarget.name} onClose={() => setTagsTarget(null)} /> : null}

      <ConfirmDialog
        open={confirmTarget !== null}
        title="Удалить участника"
        message={
          confirmTarget
            ? <>Удалить участника «<UserName login={confirmTarget.participant.login}>{
                confirmTarget.participant.display_name ||
                confirmTarget.participant.login ||
                '—'
              }</UserName>» со стрима от {formatDateNumeric(confirmTarget.stream.started_at)}?</>
            : undefined
        }
        busy={deleteMutation.isPending}
        onCancel={() => setConfirmTarget(null)}
        onConfirm={() => {
          if (!confirmTarget) return
          const { stream, participant } = confirmTarget
          setConfirmTarget(null)
          deleteMutation.mutate(
            { streamId: stream.id, userId: participant.user_id },
            {
              onSuccess: (result) =>
                toast.success(result.message || 'Участник удалён.'),
              onError: (error) => toast.error(error.message),
            },
          )
        }}
      />

      {addTarget ? (
        <AddParticipantModal
          streamId={addTarget.id}
          streamLabel={`${formatDateNumeric(addTarget.started_at)} — ${addTarget.title}`}
          existingLogins={addTarget.participants
            .map((participant) => participant.login ?? '')
            .filter(Boolean)}
          onClose={() => setAddTarget(null)}
        />
      ) : null}

      {query.isLoading && !showLiveRow ? (
        <TableSkeleton columns={8} />
      ) : query.isError && !showLiveRow ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : displayRows.length === 0 ? (
        <EmptyState hint="Измените фильтры или поисковый запрос." />
      ) : (
        <div className="flex flex-1 flex-col p-6">
          <EntityList
            columns={columns}
            rows={displayRows}
            rowKey={(stream) => stream.id}
            highlightedRowKey={highlightId}
            rowClassName={(stream) =>
              stream.live ? 'min-h-20 hot-island' : 'min-h-20'
            }
            sortKey={sortKey}
            sortDir={sortDir}
            onSort={onSortWithParticipantFilter}
            activeFilters={activeFilters}
            onFilterToggle={toggleFilter}
            gridTemplate={GRID}
            minWidth="1400px"
          />
          <Pagination
            total={total}
            limit={PAGE_SIZE}
            offset={offset}
            onChange={setOffset}
          />
        </div>
      )}
    </div>
  )
}
