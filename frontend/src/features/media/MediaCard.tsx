import { UserName } from '@/components/entity/UserName'
import { Clock3, Eye, ExternalLink, ImagePlus, Pencil, Play } from 'lucide-react'
import { Link } from 'react-router-dom'

import type { ClipView, RecordingView } from '@/api/types'
import { formatDateTime, formatHoursMinutes, formatNumber } from '@/lib/format'

export type MediaItem = ClipView | RecordingView

function isClip(item: MediaItem): item is ClipView {
  return 'external_id' in item
}

function formatClipDuration(seconds: number | null): string {
  if (seconds === null || seconds === undefined) return '—'
  const minutes = Math.floor(seconds / 60)
  const remainder = seconds % 60
  return minutes ? `${minutes}:${String(remainder).padStart(2, '0')}` : `${seconds} сек`
}

function hasEmbeddableRecording(item: RecordingView): boolean {
  return Boolean(
    item.twitch_video_id
      || item.url.match(/twitch\.tv\/(?:videos\/)?\d+/i)
      || item.url.match(/(?:youtu\.be\/|youtube\.com\/(?:watch\?v=|embed\/|shorts\/))[^?&#/]+/i),
  )
}

function recordingSourceLabel(item: RecordingView): string {
  const url = item.url.toLowerCase()
  if (item.source === 'youtube' || /(?:youtu\.be|youtube\.com)/i.test(url)) return 'YouTube'
  if (item.source === 'boosty' || /boosty\.to/i.test(url)) return 'Boosty'
  return 'Twitch'
}

function recordingSourceFilter(item: RecordingView): string {
  return `source:${recordingSourceLabel(item).toLowerCase()}`
}

export function MediaCard({
  item,
  onPlay,
  onEditPreview,
  onEditRecording,
  onEditTags,
  onFilter,
  activeFilters,
}: {
  item: MediaItem
  onPlay: (item: MediaItem) => void
  onEditPreview?: () => void
  onEditRecording?: () => void
  onEditTags?: () => void
  onFilter?: (filter: string) => void
  activeFilters?: string[]
}) {
  const clip = isClip(item)
  const thumbnail = item.thumbnail_url
  const twitchVideoId =
    !clip && !item.twitch_video_id
      ? item.url.match(/\/videos\/(\d+)/)?.[1] ?? null
      : !clip
        ? item.twitch_video_id
        : null
  const games = clip
    ? item.game_id && item.game_name
      ? [{ id: item.game_id, name: item.game_name }]
      : []
    : item.game_refs
  const duration = clip ? formatClipDuration(item.duration_seconds) : formatHoursMinutes(item.duration_minutes)
  const filterButtonClass = (filter: string, accent = false) => {
    const active = activeFilters?.includes(filter)
    if (active) {
      return accent
        ? 'max-w-full truncate rounded-full border border-[var(--accent)] bg-[var(--accent)] px-2 py-0.5 text-[11px] font-medium text-black transition-colors'
        : 'max-w-full truncate rounded-full border border-[var(--accent)] bg-[var(--accent)]/20 px-2 py-0.5 text-[11px] font-medium text-[var(--accent)] transition-colors'
    }
    return accent
      ? 'max-w-full truncate rounded-full border border-[color-mix(in_srgb,var(--accent)_25%,transparent)] px-2 py-0.5 text-[11px] text-[var(--accent)] transition-colors hover:bg-white/[0.06]'
      : 'max-w-full truncate rounded-full border border-white/10 bg-white/[0.02] px-2 py-0.5 text-[11px] text-[var(--text-muted)] transition-colors hover:bg-white/[0.06] hover:text-[var(--text)]'
  }

  return (
    <article className="overflow-hidden rounded-xl border border-white/10 bg-[var(--card-bg)] shadow-lg shadow-black/10">
      <button
        type="button"
        onClick={() => {
          if (clip || twitchVideoId || (!clip && hasEmbeddableRecording(item))) onPlay(item)
          else window.open(item.url, '_blank', 'noopener,noreferrer')
        }}
        className="group relative block aspect-video w-full overflow-hidden bg-black/30 text-white"
        aria-label={`Смотреть: ${item.title}`}
      >
        {thumbnail ? <img src={thumbnail} alt="" loading="lazy" className="absolute inset-0 h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.03]" /> : null}
        <span className="absolute inset-0 bg-black/25 transition-colors group-hover:bg-black/40" />
        <span className="relative flex h-full w-full items-center justify-center">
          <span className="flex h-11 w-11 items-center justify-center rounded-full bg-[var(--accent)] text-black shadow-lg transition-transform group-hover:scale-110 sm:h-14 sm:w-14">
            <Play className="ml-0.5 h-5 w-5 fill-current sm:ml-1 sm:h-6 sm:w-6" />
          </span>
        </span>
        {item.views_count !== null && item.views_count !== undefined ? (
          <span className="absolute bottom-1.5 left-1.5 inline-flex items-center gap-1 rounded bg-black/75 px-1.5 py-0.5 text-[11px] sm:bottom-2 sm:left-2 sm:px-2 sm:py-1 sm:text-xs">
            <Eye className="h-3 w-3 sm:h-3.5 sm:w-3.5" /> {formatNumber(item.views_count)}
          </span>
        ) : null}
        {duration !== '—' ? (
          <span className="absolute bottom-1.5 right-1.5 rounded bg-black/75 px-1.5 py-0.5 text-[11px] sm:bottom-2 sm:right-2 sm:px-2 sm:py-1 sm:text-xs">
            <span className="inline-flex items-center gap-1"><Clock3 className="h-3 w-3 sm:h-3.5 sm:w-3.5" />{duration}</span>
          </span>
        ) : null}
      </button>

      <div className="space-y-2.5 p-2.5 sm:p-3">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between sm:gap-3">
          <div className="min-w-0 sm:flex-1">
            <button
              type="button"
              onClick={() => {
                if (clip || twitchVideoId || (!clip && hasEmbeddableRecording(item))) onPlay(item)
                else window.open(item.url, '_blank', 'noopener,noreferrer')
              }}
              className="block max-w-full truncate text-left text-sm font-semibold leading-5 text-[var(--text)] transition-colors hover:text-[var(--accent)] sm:text-base"
              title={item.title}
            >{item.title}</button>
            {clip ? (
              <div className="mt-1 flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-xs leading-4 text-[var(--text-muted)]">
                <Link to={`/tabula/streams?stream_id=${item.stream_id}`} className="shrink-0 transition-colors hover:text-[var(--accent)] hover:underline">{formatDateTime(item.created_at)}</Link>
                {item.stream_title ? <Link to={`/tabula/streams?stream_id=${item.stream_id}`} className="min-w-0 flex-1 truncate transition-colors hover:text-[var(--accent)] hover:underline" title={item.stream_title}>{item.stream_title}</Link> : null}
              </div>
            ) : (
              <div className="mt-1 flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-xs leading-4 text-[var(--text-muted)]">
                <Link to={`/tabula/streams?stream_id=${item.stream_id}`} className="shrink-0 transition-colors hover:text-[var(--accent)] hover:underline">{formatDateTime(item.recorded_at)}</Link>
                {item.stream_title ? <Link to={`/tabula/streams?stream_id=${item.stream_id}`} className="min-w-0 flex-1 truncate transition-colors hover:text-[var(--accent)] hover:underline" title={item.stream_title}>{item.stream_title}</Link> : null}
              </div>
            )}
          </div>
          <div className="flex shrink-0 items-center gap-1 self-end sm:self-start">
            {onEditRecording ? <button type="button" onClick={onEditRecording} className="flex h-9 w-9 items-center justify-center rounded-md text-[var(--text-muted)] transition-colors hover:bg-white/5 hover:text-[var(--accent)]" aria-label="Редактировать запись" title="Редактировать запись"><Pencil className="h-4 w-4" /></button> : null}
            {onEditPreview ? <button type="button" onClick={onEditPreview} className="flex h-9 w-9 items-center justify-center rounded-md text-[var(--text-muted)] transition-colors hover:bg-white/5 hover:text-[var(--accent)]" aria-label="Редактировать превью" title="Редактировать превью"><ImagePlus className="h-4 w-4" /></button> : null}
            <a href={item.url} target="_blank" rel="noreferrer" className="flex h-9 w-9 items-center justify-center rounded-md text-[var(--text-muted)] transition-colors hover:bg-white/5 hover:text-[var(--accent)]" aria-label="Открыть на платформе" title="Открыть на платформе"><ExternalLink className="h-4 w-4" /></a>
          </div>
        </div>

        <div className="flex min-w-0 flex-wrap gap-1.5">
          {clip ? <>
            {item.creator_user_id && (item.creator_login || item.creator_display_name) ? (() => { const filter = `creator:${item.creator_user_id}`; return <button type="button" onClick={() => onFilter?.(filter)} aria-pressed={activeFilters?.includes(filter)} className={filterButtonClass(filter)} title={item.creator_login || item.creator_display_name || undefined}><UserName creator={item.creator_user_id}>{item.creator_login || item.creator_display_name}</UserName></button> })() : null}
            {item.game_id && item.game_name ? (() => { const filter = `game:${item.game_id}`; return <button type="button" onClick={() => onFilter?.(filter)} aria-pressed={activeFilters?.includes(filter)} className={filterButtonClass(filter, true)} title={item.game_name}>{item.game_name}</button> })() : null}
            {item.tags.map((tag) => { const filter = `tag:${tag}`; return <button key={tag} type="button" onClick={() => onFilter?.(filter)} aria-pressed={activeFilters?.includes(filter)} className={filterButtonClass(filter)} title={tag}>{tag}</button> })}
            {onEditTags ? <button type="button" onClick={onEditTags} className="shrink-0 rounded p-1 text-[var(--text-muted)] transition-colors hover:text-[var(--accent)]" title="Редактировать теги клипа" aria-label="Редактировать теги клипа"><Pencil className="h-3.5 w-3.5" /></button> : null}
          </> : <>
            {(() => { const filter = recordingSourceFilter(item); return <button type="button" onClick={() => onFilter?.(filter)} aria-pressed={activeFilters?.includes(filter)} className={filterButtonClass(filter)}>{recordingSourceLabel(item)}</button> })()}
            {games.map((game) => { const filter = `game:${game.id}`; return <button key={game.id} type="button" onClick={() => onFilter?.(filter)} aria-pressed={activeFilters?.includes(filter)} className={filterButtonClass(filter, true)} title={game.name}>{game.name}</button> })}
          </>}
        </div>
      </div>
    </article>
  )
}
