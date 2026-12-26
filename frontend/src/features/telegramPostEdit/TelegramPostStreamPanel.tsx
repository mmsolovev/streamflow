import { useMemo, useState, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import {
  CheckCircle2,
  Search,
  RotateCcw,
  Save,
  Send,
  Undo2,
} from 'lucide-react'
import { toast } from 'sonner'

import { Button } from '@/components/ui/Button'
import { ConfirmDialog } from '@/components/ui/ConfirmDialog'
import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { Skeleton } from '@/components/ui/Skeleton'
import { useDebouncedValue } from '@/hooks/useDebouncedValue'
import { ApiError } from '@/lib/apiError'
import { cn } from '@/lib/cn'
import { formatDateTime } from '@/lib/format'
import {
  checkVod,
  getPostStream,
  getPostStreamVersion,
  previewTemplate,
  publishNow,
  resetSettings,
  restoreOriginal,
  reviewEdit,
  type ReviewOutcome,
  selectTarget,
  undoEdit,
  updateSettings,
} from './api'
import type {
  AnnouncementBinding,
  PostEditSettings,
  PostStreamState,
  PostEditPreview,
} from './types'

interface Draft {
  enabled: boolean
  delay_minutes: string
  header: string
  item: string
  separator: string
  footer: string
  link_label: string
}

const REVIEW_LABELS: Record<ReviewOutcome, string> = {
  applied: 'Правка применена',
  not_applied: 'Правка не применена',
  manual: 'Оставить пост на ручном управлении',
}

const STATUS_LABELS: Record<string, string> = {
  queued: 'В очереди',
  needs_review: 'Нужна сверка',
  reviewed: 'Ручное управление',
  observed: 'Наблюдается',
  skipped: 'Пропущен',
  pending_selection: 'Нужен пост',
  waiting: 'Ждёт VOD',
  resolved: 'VOD найден',
  no_vod: 'Нет VOD',
  ready: 'Готово к правке',
  applying: 'Правится',
  edited: 'Отредактирован',
  edit_failed: 'Ошибка правки',
  failed: 'Ошибка проверки',
  undone: 'Правка отменена',
}

const STATUS_TONE: Record<string, string> = {
  queued: 'text-sky-300 bg-sky-400/10',
  needs_review: 'text-amber-300 bg-amber-400/10',
  observed: 'text-[var(--text-muted)] bg-white/5',
  skipped: 'text-[var(--text-muted)] bg-white/5',
  pending_selection: 'text-amber-300 bg-amber-400/10',
  waiting: 'text-sky-300 bg-sky-400/10',
  resolved: 'text-sky-300 bg-sky-400/10',
  no_vod: 'text-amber-300 bg-amber-400/10',
  ready: 'text-sky-300 bg-sky-400/10',
  applying: 'text-sky-300 bg-sky-400/10',
  edited: 'text-emerald-300 bg-emerald-400/10',
  edit_failed: 'text-red-300 bg-red-400/10',
  failed: 'text-red-300 bg-red-400/10',
  undone: 'text-[var(--text-muted)] bg-white/5',
}

function toDraft(settings: PostEditSettings): Draft {
  return {
    enabled: settings.enabled,
    delay_minutes: String(Math.round(settings.delay_seconds / 6) / 10),
    header: settings.header,
    item: settings.item,
    separator: settings.separator,
    footer: settings.footer,
    link_label: settings.link_label,
  }
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Не удалось выполнить действие.'
}

function StatusBadge({ status }: { status: string }) {
  return (
    <span
      className={cn(
        'rounded px-1.5 py-0.5 text-[11px] uppercase tracking-wide',
        STATUS_TONE[status] ?? 'text-[var(--text-muted)] bg-white/5',
      )}
    >
      {STATUS_LABELS[status] ?? status}
    </span>
  )
}

function formatRecordingDuration(minutes: number | null): string {
  if (minutes == null) return 'длительность неизвестна'
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return hours ? `${hours} ч ${rest} мин` : `${rest} мин`
}

function Field({
  label,
  hint,
  children,
}: {
  label: string
  hint?: string
  children: ReactNode
}) {
  return (
    <label className="block">
      <span className="mb-1 flex items-baseline justify-between gap-2 text-xs uppercase tracking-wide text-[var(--text-muted)]">
        {label}
        {hint ? (
          <span className="normal-case tracking-normal opacity-70">{hint}</span>
        ) : null}
      </span>
      {children}
    </label>
  )
}

const inputClass =
  'w-full rounded-md border border-white/10 bg-black/20 px-2.5 py-1.5 text-sm text-[var(--text)] outline-none transition-colors focus:border-[var(--accent)]'

type TemplateSegment =
  | { id: string; kind: 'text'; value: string }
  | { id: string; kind: 'vod' }

function initialTemplateSegments(draft: Draft): TemplateSegment[] {
  return [
    { id: 'text-before', kind: 'text', value: draft.header },
    { id: 'vod', kind: 'vod' },
    { id: 'text-after', kind: 'text', value: draft.footer },
  ]
}

function draftFromSegments(segments: TemplateSegment[], draft: Draft): Draft {
  const blockIndex = segments.findIndex((segment) => segment.kind === 'vod')
  return {
    ...draft,
    header: segments
      .slice(0, blockIndex)
      .filter((segment): segment is Extract<TemplateSegment, { kind: 'text' }> => segment.kind === 'text')
      .map((segment) => segment.value)
      .join(''),
    footer: segments
      .slice(blockIndex + 1)
      .filter((segment): segment is Extract<TemplateSegment, { kind: 'text' }> => segment.kind === 'text')
      .map((segment) => segment.value)
      .join(''),
  }
}

function TemplateComposer({
  draft,
  setDraft,
}: {
  draft: Draft
  setDraft: (next: Draft) => void
}) {
  const [segments, setSegments] = useState<TemplateSegment[]>(() => initialTemplateSegments(draft))
  const [dragOver, setDragOver] = useState<number | null>(null)
  const [selectedBlock, setSelectedBlock] = useState<'vod'>('vod')

  const updateSegments = (next: TemplateSegment[]) => {
    setSegments(next)
    setDraft(draftFromSegments(next, draft))
  }

  const moveBlock = (targetIndex: number) => {
    const blockIndex = segments.findIndex((segment) => segment.kind === 'vod')
    if (blockIndex < 0) return
    const next = [...segments]
    const [block] = next.splice(blockIndex, 1)
    next.splice(Math.min(targetIndex, next.length), 0, block)
    updateSegments(next)
    setDragOver(null)
  }

  return (
    <div className="space-y-3">
      <div>
        <div className="mb-1 flex items-baseline justify-between gap-2 text-xs uppercase tracking-wide text-[var(--text-muted)]">
          <span>Конструктор текста поста</span>
          <span className="normal-case tracking-normal opacity-70">перетащите блок</span>
        </div>
        <div
          className="min-h-36 rounded-md border border-[var(--accent)]/35 bg-[#17212b] p-3 text-[15px] leading-relaxed text-white"
          onDragLeave={() => setDragOver(null)}
        >
          {Array.from({ length: segments.length + 1 }).map((_, index) => (
            <div key={`drop-${index}`}>
              <div
                className={cn(
                  'h-2 rounded transition-colors',
                  dragOver === index ? 'bg-[var(--accent)]/60' : 'bg-transparent',
                )}
                onDragOver={(event) => {
                  event.preventDefault()
                  setDragOver(index)
                }}
                onDrop={(event) => {
                  event.preventDefault()
                  moveBlock(index)
                }}
              />
              {segments[index] ? (
                segments[index].kind === 'text' ? (
                  <textarea
                    value={segments[index].value}
                    onChange={(event) => {
                      const next = [...segments]
                      next[index] = { id: segments[index].id, kind: 'text', value: event.target.value }
                      updateSegments(next)
                    }}
                    rows={Math.max(2, Math.min(7, segments[index].value.split('\n').length + 1))}
                    aria-label="Постоянный текст шаблона"
                    className="block w-full resize-y border-0 bg-transparent p-0 font-mono text-sm leading-relaxed text-white outline-none placeholder:text-white/35"
                    placeholder="Постоянный текст поста"
                  />
                ) : (
                  <button
                    type="button"
                    draggable
                    onDragStart={(event) => {
                      event.dataTransfer.effectAllowed = 'move'
                      event.dataTransfer.setData('text/plain', 'vod')
                    }}
                    onClick={() => setSelectedBlock('vod')}
                    className={cn(
                      'my-1 inline-flex cursor-grab items-center rounded border px-2 py-1 text-sm font-medium active:cursor-grabbing',
                      selectedBlock === 'vod'
                        ? 'border-[var(--accent)] bg-[var(--accent)]/20 text-white'
                        : 'border-white/20 bg-white/10 text-white/80',
                    )}
                    title="Перетащить блок ссылок на VOD"
                  >
                    🔗 Ссылки на VOD
                  </button>
                )
              ) : null}
            </div>
          ))}
        </div>
        <div className="mt-1 text-[11px] text-[var(--text-muted)]">
          Синие зоны показывают, куда можно переместить переменный блок. Текст внутри поля остаётся постоянным.
        </div>
      </div>

      <div className="rounded-md border border-white/10 bg-black/10 p-3">
        <div className="mb-2 text-xs uppercase tracking-wide text-[var(--text-muted)]">Блоки</div>
        <button
          type="button"
          draggable
          onDragStart={(event) => {
            event.dataTransfer.effectAllowed = 'move'
            event.dataTransfer.setData('text/plain', 'vod')
          }}
          onClick={() => setSelectedBlock('vod')}
          className="rounded border border-[var(--accent)]/50 bg-[var(--accent)]/10 px-2.5 py-1.5 text-sm text-[var(--text)] hover:bg-[var(--accent)]/20"
        >
          🔗 Ссылки на VOD
        </button>
        {selectedBlock === 'vod' ? (
          <div className="mt-3 space-y-3 border-t border-white/10 pt-3 text-xs text-[var(--text-muted)]">
            <div>
              <div className="font-medium text-[var(--text)]">Ссылки на VOD</div>
              <div className="mt-1 leading-relaxed">
                Этот блок повторяется для каждой найденной записи. Внутри можно использовать токен <code className="rounded bg-white/10 px-1">{'{{link}}'}</code> — он станет кликабельной ссылкой.
              </div>
              <div className="mt-1 text-[11px] opacity-80">Пример: 🎥{'{{link}}'}~</div>
            </div>
            <Field label="Содержимое блока" hint="{{link}} обязателен">
              <textarea
                rows={3}
                value={draft.item}
                onChange={(event) => setDraft({ ...draft, item: event.target.value })}
                className={cn(inputClass, 'resize-y font-mono')}
              />
            </Field>
            <Field label="Разделитель" hint="между VOD">
              <textarea
                rows={2}
                value={draft.separator}
                onChange={(event) => setDraft({ ...draft, separator: event.target.value })}
                className={cn(inputClass, 'resize-y font-mono')}
              />
            </Field>
            <Field label="Текст ссылки" hint="виден в Telegram">
              <input
                value={draft.link_label}
                onChange={(event) => setDraft({ ...draft, link_label: event.target.value })}
                className={inputClass}
              />
            </Field>
          </div>
        ) : null}
      </div>
    </div>
  )
}

function TelegramMessageMock({
  label,
  status,
  imageUrl,
  html,
  fallback,
}: {
  label: string
  status: string
  imageUrl: string | null
  html: string
  fallback: string
}) {
  return (
    <div className="mx-auto w-full max-w-md overflow-hidden rounded-lg border border-white/10 bg-[#17212b] shadow-lg shadow-black/20">
      <div className="flex items-center justify-between gap-2 border-b border-white/10 px-3 py-2 text-xs">
        <span className="font-medium text-white">{label}</span>
        <span className="text-white/55">{status}</span>
      </div>
      {imageUrl ? <img src={imageUrl} alt="" className="block h-auto w-full object-contain" /> : null}
      <div className="min-h-20 whitespace-pre-wrap break-words px-3 py-3 text-[15px] leading-relaxed text-white [&_a]:text-[#6ab3f3] [&_a]:underline">
        {html ? <div dangerouslySetInnerHTML={{ __html: html }} /> : fallback}
      </div>
    </div>
  )
}

export function TelegramPostStreamPanel() {
  const queryClient = useQueryClient()
  const [runId, setRunId] = useState<number | null>(null)
  const [decision, setDecision] = useState<Parameters<typeof reviewEdit>[0] | null>(null)
  const [page, setPage] = useState({ search: '', offset: 0 })
  const [announcementSearch, setAnnouncementSearch] = useState('')
  const [draftState, setDraftState] = useState<{ key: string; draft: Draft } | null>(null)
  const [confirmAction, setConfirmAction] = useState<
    'reset' | 'publish' | 'undo' | 'restore' | null
  >(null)

  const search = useDebouncedValue(announcementSearch.trim())
  const offset = page.search === search ? page.offset : 0
  const changePage = (offset: number) => setPage({ search, offset })
  const query = useQuery({
    queryKey: ['telegram-post-edit', runId, offset, search],
    queryFn: async ({ queryKey, signal }) => {
      const cached = queryClient.getQueryState<PostStreamState>(queryKey)
      // Mutations explicitly invalidate the whole view, including lists and filters.
      if (cached?.data?.version && !cached.isInvalidated &&
          Date.now() - cached.dataUpdatedAt < 30_000) {
        const version = await getPostStreamVersion(runId, signal)
        if (version === cached.data.version) return cached.data
      }
      return getPostStream(runId, {
        announcements_offset: offset,
        announcement_search: search || undefined,
      }, signal)
    },
    // Keep the search input mounted while loading another page for the same selection.
    placeholderData: (previous, previousQuery) =>
      previousQuery?.queryKey[1] === runId ? previous : undefined,
    gcTime: 30_000,
    refetchInterval: (current) => {
      const error = current.state.error
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) return false
      const status = current.state.data?.target?.status
      return status === 'applying' || status === 'waiting' || status === 'queued' ? 5000 : false
    },
  })

  const settings = query.data?.settings
  const target = query.data?.target
  const settingsKey = settings ? JSON.stringify(settings) : ''
  const draft = draftState?.draft ?? (settings ? toDraft(settings) : null)
  const conflict = draftState != null && draftState.key !== settingsKey
  const setDraft = (next: Draft) => setDraftState({ key: draftState?.key ?? settingsKey, draft: next })

  // The full response already contains the saved template rendered for this job.
  const previewInput = useMemo(() => {
    if (!draftState || !target || !settings) return null
    const { header, item, separator, footer, link_label } = draftState.draft
    if (header === settings.header && item === settings.item && separator === settings.separator &&
        footer === settings.footer && link_label === settings.link_label) return null
    return { run_id: target.id, header, item, separator, footer, link_label }
  }, [draftState, target, settings])
  const delayedPreview = useDebouncedValue(previewInput, 350)
  const preview = useQuery({
    queryKey: ['telegram-template-preview', query.data?.version, delayedPreview],
    enabled: previewInput !== null && delayedPreview === previewInput,
    queryFn: ({ signal }) => previewTemplate(delayedPreview!, signal),
    retry: false,
    gcTime: 0,
  })
  const customPreview = previewInput && delayedPreview === previewInput ? preview.data : null
  const displayedPreview: PostEditPreview = customPreview ?? query.data?.preview ?? {
    text: '',
    html: '',
    media_kind: null,
    image_url: null,
    character_count: 0,
    character_limit: 0,
    is_sample: false,
    vod_urls: [],
  }

  const refresh = () =>
    queryClient.invalidateQueries({ queryKey: ['telegram-post-edit'] })

  const saveMutation = useMutation({
    mutationFn: () => {
      if (!draft) throw new Error('Форма не загружена.')
      const minutes = Number(draft.delay_minutes.replace(',', '.'))
      if (!Number.isFinite(minutes) || minutes < 0) {
        throw new Error('Некорректная задержка.')
      }
      return updateSettings({
        enabled: draft.enabled,
        delay_seconds: Math.round(minutes * 60),
        header: draft.header,
        item: draft.item,
        separator: draft.separator,
        footer: draft.footer,
        link_label: draft.link_label,
      })
    },
    onSuccess: () => {
      setDraftState(null)
      toast.success('Настройки сохранены.')
      void refresh()
    },
    onError: (error) => toast.error(errorMessage(error)),
  })

  const resetMutation = useMutation({
    mutationFn: resetSettings,
    onSuccess: () => {
      setDraftState(null)
      toast.success('Шаблон сброшен к значениям по умолчанию.')
      setConfirmAction(null)
      void refresh()
    },
    onError: (error) => {
      setConfirmAction(null)
      toast.error(errorMessage(error))
    },
  })

  const targetMutation = useMutation({
    mutationFn: ({ runId, announcementId }: { runId: number; announcementId: number }) => {
      return selectTarget(runId, announcementId)
    },
    onSuccess: (result) => {
      toast.success(result.message)
      if (result.run_id) setRunId(result.run_id)
      void refresh()
    },
    onError: (error) => toast.error(errorMessage(error)),
  })

  const checkMutation = useMutation({
    mutationFn: async () => {
      const id = query.data?.target?.id
      if (!id) throw new Error('Стрим не выбран.')
      return { runId: id, result: await checkVod(id) }
    },
    onSuccess: ({ runId: checkedRunId, result }) => {
      if (result.run_id && result.run_id !== checkedRunId) {
        setRunId(result.run_id)
      }
      if (result.available) {
        toast.success('VOD доступен.')
      } else {
        toast.error(result.error || 'VOD не найден.')
      }
      void refresh()
    },
    onError: (error) => toast.error(errorMessage(error)),
  })

  const publishMutation = useMutation({
    mutationFn: () => {
      if (!query.data?.target) throw new Error('Стрим не выбран.')
      return publishNow(query.data.target.id)
    },
    onSuccess: (result) => {
      toast.success(result.message)
      setConfirmAction(null)
      void refresh()
    },
    onError: (error) => {
      setConfirmAction(null)
      toast.error(errorMessage(error))
    },
  })

  const undoMutation = useMutation({
    mutationFn: () => {
      if (!query.data?.target) throw new Error('Стрим не выбран.')
      return undoEdit(query.data.target.id)
    },
    onSuccess: (result) => {
      toast.success(result.message)
      setConfirmAction(null)
      void refresh()
    },
    onError: (error) => {
      setConfirmAction(null)
      toast.error(errorMessage(error))
    },
  })

  const restoreMutation = useMutation({
    mutationFn: () => {
      if (!query.data?.target) throw new Error('Стрим не выбран.')
      return restoreOriginal(query.data.target.id)
    },
    onSuccess: (result) => {
      toast.success(result.message)
      setConfirmAction(null)
      void refresh()
    },
    onError: (error) => {
      setConfirmAction(null)
      toast.error(errorMessage(error))
    },
  })

  const reviewMutation = useMutation({
    mutationFn: reviewEdit,
    onSuccess: (result) => toast.success(result.message),
    onError: (error) => toast.error(errorMessage(error)),
    onSettled: () => {
      setDecision(null)
      void refresh()
    },
  })

  if (query.isLoading) {
    return (
      <div className="grid gap-4 p-6 lg:grid-cols-[320px_1fr_1fr]">
        {Array.from({ length: 3 }).map((_, index) => (
          <Skeleton key={index} className="h-80" />
        ))}
      </div>
    )
  }
  if (query.isError && (!query.data || (query.error instanceof ApiError &&
      (query.error.status === 401 || query.error.status === 403)))) {
    return <ErrorState error={query.error} onRetry={() => void query.refetch()} />
  }

  const data = query.data
  if (!data) return null

  const selectedPost = target?.announcement_id
    ? data.announcements.find((post) => post.id === target.announcement_id)
    : null

  const needsReview = target?.status === 'needs_review'
  const operation = data.operations.find((op) => op.status === 'needs_review' && op.job_id === target?.id)
  const blocked = needsReview || target?.status === 'applying' || target?.status === 'queued'
  const busy =
    reviewMutation.isPending ||
    saveMutation.isPending ||
    resetMutation.isPending ||
    targetMutation.isPending ||
    publishMutation.isPending ||
    undoMutation.isPending ||
    restoreMutation.isPending
  const canPublish =
    Boolean(target?.announcement_id) &&
    Boolean(target?.recordings.length) &&
    (target?.status === 'resolved' || target?.status === 'ready')
  const canUndo = target?.status === 'edited'
  const canRestore = target?.status === 'edited'

  return (
    <div className="grid h-full min-h-0 flex-1 gap-4 p-4 xl:grid-cols-3">
      <section className="flex h-full min-h-0 min-w-0 w-full flex-col overflow-hidden border border-white/10 bg-[var(--card-bg)]">
        <header className="border-b border-white/10 px-4 py-3">
          <h2 className="font-social text-sm uppercase tracking-wide">
            Настройки правки
          </h2>
          {query.isError && <p role="alert">Не удалось обновить данные. {errorMessage(query.error)}</p>}
          {conflict && (
            <div role="alert" className="text-sm text-amber-300">
              Настройки изменились. Ваш черновик сохранён в форме.
              <Button variant="subtle" onClick={() => setDraftState(null)}>Загрузить новые настройки</Button>
            </div>
          )}
        </header>

        {draft ? (
          <div className="flex min-h-0 flex-1 flex-col">
            <div className="space-y-4 overflow-y-auto px-4 py-4">
              <div className="flex items-center justify-between gap-3 rounded-md border border-white/10 px-3 py-2">
                <div>
                  <div className="text-sm">Автоматическая правка</div>
                  <div className="text-xs text-[var(--text-muted)]">
                    Отключение не мешает выбирать пост и публиковать вручную.
                  </div>
                </div>
                <button
                  type="button"
                  aria-label="Автоматическая правка"
                  aria-pressed={draft.enabled}
                  onClick={() => setDraft({ ...draft, enabled: !draft.enabled })}
                  className={cn(
                    'relative h-6 w-11 shrink-0 rounded-full transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)]',
                    draft.enabled ? 'bg-[var(--accent)]' : 'bg-white/15',
                  )}
                >
                  <span
                    className={cn(
                      'absolute left-0.5 top-0.5 h-5 w-5 rounded-full bg-white transition-transform',
                      draft.enabled ? 'translate-x-5' : 'translate-x-0.5',
                    )}
                  />
                </button>
              </div>

              <Field label="Задержка" hint="минут после конца стрима">
                <input
                  type="number"
                  min={0}
                  step={0.5}
                  value={draft.delay_minutes}
                  onChange={(event) =>
                    setDraft({ ...draft, delay_minutes: event.target.value })
                  }
                  className={inputClass}
                />
              </Field>

              {previewInput && preview.isError && <p role="alert">{errorMessage(preview.error)}</p>}
              <TemplateComposer key={draftState?.key ?? settingsKey} draft={draft} setDraft={setDraft} />

              <div className="rounded-md border border-white/10 bg-black/10 px-3 py-2 text-xs text-[var(--text-muted)]">
                {previewInput && (previewInput !== delayedPreview || preview.isFetching)
                  ? 'Предпросмотр обновляется…'
                  : `В предпросмотре: ${displayedPreview.character_count}/${displayedPreview.character_limit} символов`}
              </div>
            </div>

            <div className="flex items-center gap-2 border-t border-white/10 px-4 py-3">
              <Button
                variant="primary"
                onClick={() => saveMutation.mutate()}
                disabled={busy || conflict}
              >
                <Save className="h-4 w-4" /> Сохранить
              </Button>
              <Button
                variant="subtle"
                onClick={() => setConfirmAction('reset')}
                disabled={busy}
              >
                <RotateCcw className="h-4 w-4" /> По умолчанию
              </Button>
            </div>
          </div>
        ) : null}
      </section>

      <section className="flex h-full min-h-0 flex-col overflow-hidden border border-white/10 bg-[var(--card-bg)]">
        <header className="flex items-center justify-between gap-3 border-b border-white/10 px-4 py-3">
          <div>
            <h2 className="font-sans text-sm font-semibold uppercase tracking-wide">Анонсы Telegram</h2>
            <p className="mt-1 text-xs text-[var(--text-muted)]">{data.announcements_total} постов</p>
          </div>
          <div className="flex min-w-0 items-center gap-2">
            <div className="relative w-48 max-w-[45vw]">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]" />
              <input
                maxLength={100}
                value={announcementSearch}
                onChange={(event) => setAnnouncementSearch(event.target.value)}
                placeholder="Поиск постов"
                className={cn(inputClass, 'pl-8')}
              />
            </div>
            <span className="flex items-center gap-1">
              <Button
                size="sm"
                variant="ghost"
                disabled={query.isPlaceholderData || offset === 0}
                onClick={() => changePage(Math.max(0, offset - data.announcements_limit))}
              >
                ‹
              </Button>
              <Button
                size="sm"
                variant="ghost"
                disabled={query.isPlaceholderData || offset + data.announcements_limit >= data.announcements_total}
                onClick={() => changePage(offset + data.announcements_limit)}
              >
                ›
              </Button>
            </span>
          </div>
        </header>

        <div className="flex min-h-0 w-full flex-1 flex-col">
          <div className="flex items-center justify-end border-b border-white/10 px-4 py-2 text-xs text-[var(--text-muted)]">
            <div className="flex items-center justify-between gap-2 text-xs uppercase tracking-wide text-[var(--text-muted)]">
              <span>
                {data.announcements_total
                  ? `${data.announcements_offset + 1}–${Math.min(data.announcements_offset + data.announcements.length, data.announcements_total)}`
                  : '0'}
              </span>
            </div>
          </div>
          <div className="min-h-0 w-full flex-1 overflow-y-auto">
            {data.announcements.length ? (
              data.announcements.map((post) => {
                const selected = target?.announcement_id === post.id
                const selectionRunId = post.bindings[0]?.job_id ?? target?.id ?? null
                const recordingCount = post.bindings.reduce(
                  (total, binding) => total + binding.recordings.length,
                  0,
                )
                return (
                  <div
                    key={post.id}
                    className={cn(
                      'w-full min-w-0 border-b border-white/5 px-4 py-3',
                      selected ? 'bg-[var(--accent)]/10' : '',
                    )}
                  >
                    <div className="flex items-center justify-between gap-2 text-xs text-[var(--text-muted)]">
                      <span>
                        #{post.message_id} · {formatDateTime(post.posted_at)}
                      </span>
                      <span className="flex items-center gap-1.5">
                        {post.media_kind ? 'медиа' : 'текст'}
                        <StatusBadge status={post.status} />
                      </span>
                    </div>
                    <p className="mt-1 line-clamp-2 text-sm text-[var(--text)]">
                      {post.preview || 'Без текста'}
                    </p>
                    <div className="mt-2 text-xs text-[var(--text-muted)]">
                      {post.bindings.length ? (
                        <details>
                          <summary className="cursor-pointer select-none">
                            Стримов: {post.bindings.length} Записей: {recordingCount}
                          </summary>
                          <div className="mt-2 space-y-2 border-l border-white/10 pl-3">
                            {post.bindings.map((binding: AnnouncementBinding) => (
                              <div key={binding.job_id} className="space-y-1">
                                <div className="flex items-center justify-between gap-2">
                                  {binding.stream_db_id ? (
                                    <Link
                                      to={`/streams?stream_id=${binding.stream_db_id}`}
                                      className="min-w-0 truncate text-[var(--text)] hover:text-[var(--accent)] hover:underline"
                                    >
                                      {binding.stream_title || `Стрим ${binding.stream_id}`}
                                    </Link>
                                  ) : (
                                    <span className="min-w-0 truncate text-[var(--text)]">
                                      {binding.stream_title || `Стрим ${binding.stream_id}`}
                                    </span>
                                  )}
                                </div>
                                {binding.recordings.length ? (
                                  binding.recordings.map((recording) => (
                                    <Link
                                      key={recording.id}
                                      to={`/media/recordings?filters=recording%3A${recording.id}`}
                                      className="block truncate pl-2 text-[11px] text-[var(--accent)] hover:underline"
                                    >
                                      ↳ VOD #{recording.twitch_video_id || recording.id} · {formatRecordingDuration(recording.duration_minutes)}
                                    </Link>
                                  ))
                                ) : (
                                  <div className="text-[11px]">VOD не найден</div>
                                )}
                              </div>
                            ))}
                          </div>
                        </details>
                      ) : (
                        'Стрим не связан'
                      )}
                    </div>
                    <div className="mt-2 flex items-center justify-end gap-2">
                      <Button
                        size="sm"
                        variant={selected ? 'subtle' : 'ghost'}
                        disabled={!selectionRunId || selected || busy || blocked || query.isPlaceholderData}
                        onClick={() => selectionRunId && targetMutation.mutate({ runId: selectionRunId, announcementId: post.id })}
                        title={selectionRunId ? 'Показать подробности анонса справа' : 'У анонса нет связанной задачи'}
                      >
                        {selected ? 'Выбран' : 'Выбрать'}
                      </Button>
                    </div>
                  </div>
                )
              })
            ) : (
              <EmptyState
                title="Постов не найдено"
                hint="Посты появляются после публикации в канале."
              />
            )}
          </div>
        </div>
      </section>

      <section className="flex h-full min-h-0 flex-col overflow-hidden border border-white/10 bg-[var(--card-bg)]">
        <header className="flex items-center justify-between gap-2 border-b border-white/10 px-4 py-3">
          <div>
            <h2 className="font-social text-sm uppercase tracking-wide">Результат</h2>
            <p className="mt-1 text-xs text-[var(--text-muted)]">
              Проверка и сверка не меняют Telegram.
            </p>
          </div>
        </header>

        <div className="min-h-0 space-y-4 overflow-y-auto px-4 py-4">
          {data.runs.filter((run) => run.status === 'needs_review' && run.id !== target?.id).map((run) => (
            <Button key={run.id} variant="subtle" onClick={() => setRunId(run.id)}>
              Сверить правку · {run.stream_title || run.stream_id}
            </Button>
          ))}
          {target ? (
            <>
              <StatusBadge status={target.status} />
              {blocked && target.activity_since && (
                <span className="text-sm text-white/70"> В этом статусе с {formatDateTime(target.activity_since)}</span>
              )}
              {target.last_error && <p role="alert" className="text-sm text-amber-300">{target.last_error}</p>}
              {needsReview && operation && (
                <div className="space-y-3 rounded-md border border-amber-400/40 p-3 text-sm">
                  <p>Операция №{operation.id}. Откройте пост в канале и проверьте текст и ссылки. Убедитесь, что прежний запрос завершён.</p>
                  <div>До правки</div>
                  <p className="whitespace-pre-wrap break-words text-white/70">{operation.before_text}</p>
                  {operation.before_urls.map((url) => <p key={url} className="break-all">{url}</p>)}
                  <div>Ожидаемый результат</div>
                  <p className="whitespace-pre-wrap break-words text-white/70">{operation.after_text}</p>
                  {operation.after_urls.map((url) => <p key={url} className="break-all">{url}</p>)}
                  {(Object.keys(REVIEW_LABELS) as ReviewOutcome[]).map((outcome) => (
                    <Button key={outcome} variant="subtle" disabled={busy}
                      onClick={() => setDecision({ run_id: target.id, operation_id: operation.id, outcome })}>
                      {REVIEW_LABELS[outcome]}
                    </Button>
                  ))}
                </div>
              )}
              {selectedPost ? (
                <div className="space-y-3">
                  <TelegramMessageMock
                    label="Последний сохранённый снимок"
                    status={selectedPost.status === 'edited' ? 'отредактирован ботом' : 'оригинал анонса'}
                    imageUrl={selectedPost.image_url}
                    html={selectedPost.current_html || ''}
                    fallback={selectedPost.current_text || selectedPost.original_text || 'Нет сохранённого текста'}
                  />
                  <TelegramMessageMock
                    label="Заготовка"
                    status={displayedPreview.is_sample ? 'пример без найденного VOD' : 'будущий текст по шаблону'}
                    imageUrl={selectedPost.image_url || displayedPreview.image_url}
                    html={displayedPreview.html}
                    fallback={displayedPreview.text || 'Пустой текст'}
                  />
                </div>
              ) : null}
              {!selectedPost ? (
                <TelegramMessageMock
                  label="Заготовка"
                  status={displayedPreview.is_sample ? 'пример без выбранного поста' : 'будущий текст по шаблону'}
                  imageUrl={displayedPreview.image_url}
                  html={displayedPreview.html}
                  fallback={displayedPreview.text || 'Пустой текст'}
                />
              ) : null}
              <div className="text-right text-xs text-[var(--text-muted)]">
                Заготовка: {displayedPreview.character_count}/{displayedPreview.character_limit} символов
              </div>

            </>
          ) : (
            <EmptyState title="Выберите стрим" />
          )}
        </div>

        <div className="flex flex-wrap gap-2 border-t border-white/10 px-4 py-3">
          <Button
            variant="ghost"
            onClick={() => checkMutation.mutate()}
            disabled={!target || blocked || checkMutation.isPending}
            title="Проверить VOD и обновить только данные в БД"
          >
            <CheckCircle2 className="h-4 w-4" /> Проверить VOD
          </Button>
          <Button
            variant="primary"
            onClick={() => setConfirmAction('publish')}
            disabled={!canPublish || busy}
            title={canPublish ? 'Изменить выбранный пост в Telegram' : 'Сначала выберите пост и найдите VOD'}
          >
            <Send className="h-4 w-4" /> Опубликовать сейчас
          </Button>
          <Button
            variant="subtle"
            onClick={() => setConfirmAction('undo')}
            disabled={!canUndo || busy}
          >
            <Undo2 className="h-4 w-4" /> Отменить правку
          </Button>
          <Button
            variant="ghost"
            onClick={() => setConfirmAction('restore')}
            disabled={!canRestore || busy}
          >
            <RotateCcw className="h-4 w-4" /> Вернуть оригинал
          </Button>
        </div>
        {!canPublish && target && !blocked ? (
          <div className="border-t border-white/10 px-4 py-2 text-xs text-[var(--text-muted)]">
            Публикация станет доступна после выбора поста и успешной проверки хотя бы одного VOD.
          </div>
        ) : null}
      </section>

      <ConfirmDialog
        open={decision !== null}
        title={decision ? REVIEW_LABELS[decision.outcome] : ''}
        message={decision?.outcome === 'manual'
          ? 'Бот перестанет править этот пост. Содержимое канала не изменится.'
          : 'Подтвердите результат после проверки поста в канале. Решение сохранится в журнале без повторной отправки.'}
        confirmLabel="Сохранить сверку"
        busy={reviewMutation.isPending}
        onCancel={() => setDecision(null)}
        onConfirm={() => decision && reviewMutation.mutate(decision)}
      />
      <ConfirmDialog
        open={confirmAction === 'reset'}
        title="Сбросить шаблон?"
        message="Заголовок, запись, разделитель, подвал, текст ссылки и задержка вернутся к значениям по умолчанию."
        confirmLabel="Сбросить"
        busy={resetMutation.isPending}
        onCancel={() => setConfirmAction(null)}
        onConfirm={() => resetMutation.mutate()}
      />
      <ConfirmDialog
        open={confirmAction === 'publish'}
        title="Опубликовать сейчас?"
        message="Бот проверит VOD и отредактирует выбранный пост, не дожидаясь задержки."
        confirmLabel="Опубликовать"
        busy={publishMutation.isPending}
        onCancel={() => setConfirmAction(null)}
        onConfirm={() => publishMutation.mutate()}
      />
      <ConfirmDialog
        open={confirmAction === 'undo'}
        title="Отменить правку?"
        message="Пост вернётся к состоянию до последней правки бота. Задание можно запустить снова."
        confirmLabel="Отменить правку"
        busy={undoMutation.isPending}
        onCancel={() => setConfirmAction(null)}
        onConfirm={() => undoMutation.mutate()}
      />
      <ConfirmDialog
        open={confirmAction === 'restore'}
        title="Вернуть оригинал?"
        message="Пост вернётся к первоначальному тексту анонса, все правки бота будут отменены."
        confirmLabel="Вернуть оригинал"
        busy={restoreMutation.isPending}
        onCancel={() => setConfirmAction(null)}
        onConfirm={() => restoreMutation.mutate()}
      />
    </div>
  )
}
