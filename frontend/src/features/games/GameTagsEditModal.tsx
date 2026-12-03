import { useEffect, useMemo, useState } from 'react'
import { Pencil, Plus, X } from 'lucide-react'
import { toast } from 'sonner'

import { getGameTags, listTaxonomyOptions, updateGameTags } from '@/features/games/api'
import { useQuery, useQueryClient } from '@tanstack/react-query'

export function GameTagsEditButton({ onClick, gameName }: { onClick: () => void; gameName: string }) {
  return (
    <button type="button" onClick={onClick} title={`Редактировать теги: ${gameName}`} aria-label={`Редактировать теги: ${gameName}`} className="shrink-0 rounded p-1 text-[var(--text-muted)] hover:text-[var(--accent)]">
      <Pencil className="h-3.5 w-3.5" />
    </button>
  )
}

function TagGroup({
  title,
  values,
  options,
  onChange,
}: {
  title: string
  values: string[]
  options: string[]
  onChange: (values: string[]) => void
}) {
  const [custom, setCustom] = useState('')
  const available = useMemo(
    () => options.filter((option) => !values.some((value) => value.toLowerCase() === option.toLowerCase())),
    [options, values],
  )

  const add = (value: string) => {
    const normalized = value.trim()
    if (!normalized || values.some((item) => item.toLowerCase() === normalized.toLowerCase())) return
    onChange([...values, normalized])
    setCustom('')
  }

  return (
    <div className="space-y-2">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">{title}</h3>
      <div className="flex flex-wrap gap-1.5">
        {values.map((value) => (
          <span key={value.toLowerCase()} className="inline-flex items-center gap-1 rounded-full bg-[var(--accent)] px-2 py-1 text-xs text-black">
            {value}
            <button type="button" onClick={() => onChange(values.filter((item) => item !== value))} aria-label={`Удалить тег ${value}`}>
              <X className="h-3 w-3" />
            </button>
          </span>
        ))}
        {!values.length ? <span className="text-xs text-[var(--text-muted)]">Нет тегов</span> : null}
      </div>
      <div className="flex flex-wrap gap-2">
        <select
          value=""
          onChange={(event) => add(event.target.value)}
          className="min-w-0 flex-1 rounded-md border border-white/15 bg-[var(--section-bg)] px-2 py-1.5 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
        >
          <option value="">Добавить существующий…</option>
          {available.map((option) => <option key={option} value={option}>{option}</option>)}
        </select>
        <input
          value={custom}
          onChange={(event) => setCustom(event.target.value)}
          onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); add(custom) } }}
          placeholder="Свой тег"
          className="min-w-0 flex-1 rounded-md border border-white/15 bg-[var(--section-bg)] px-2 py-1.5 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
        />
        <button type="button" onClick={() => add(custom)} disabled={!custom.trim()} className="rounded-md border border-white/15 p-1.5 text-[var(--text-muted)] hover:border-[var(--accent)] hover:text-[var(--text)] disabled:opacity-40" title="Добавить свой тег" aria-label="Добавить свой тег">
          <Plus className="h-4 w-4" />
        </button>
      </div>
    </div>
  )
}

function GameTagsEditContent({
  gameId,
  gameName,
  initialGenres,
  initialPlatforms,
  genreOptions,
  platformOptions,
  onClose,
}: {
  gameId: number
  gameName: string
  initialGenres: string[]
  initialPlatforms: string[]
  genreOptions: string[]
  platformOptions: string[]
  onClose: () => void
}) {
  const queryClient = useQueryClient()
  const [genres, setGenres] = useState(initialGenres)
  const [platforms, setPlatforms] = useState(initialPlatforms)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const handleKey = (event: KeyboardEvent) => { if (event.key === 'Escape' && !busy) onClose() }
    document.addEventListener('keydown', handleKey)
    return () => document.removeEventListener('keydown', handleKey)
  }, [busy, onClose])

  const save = async () => {
    setBusy(true)
    try {
      await updateGameTags(gameId, { genres, platforms })
      void queryClient.invalidateQueries({ queryKey: ['games'] })
      void queryClient.invalidateQueries({ queryKey: ['releases'] })
      void queryClient.invalidateQueries({ queryKey: ['recommendations'] })
      void queryClient.invalidateQueries({ queryKey: ['streams'] })
      toast.success('Теги игры сохранены.')
      onClose()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Не удалось сохранить теги.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="fixed inset-0 z-[95] flex items-center justify-center bg-black/70 p-3" onClick={() => !busy && onClose()}>
      <section role="dialog" aria-modal="true" aria-labelledby="game-tags-edit-title" onClick={(event) => event.stopPropagation()} className="max-h-[94vh] w-full max-w-2xl overflow-y-auto rounded-xl border border-white/10 bg-[var(--card-bg)] shadow-2xl">
        <header className="flex items-start justify-between gap-4 border-b border-white/10 p-4 sm:p-5">
          <div><h2 id="game-tags-edit-title" className="font-social text-sm uppercase">Редактирование тегов</h2><p className="mt-1 text-sm text-[var(--text-muted)]">{gameName}</p></div>
          <button type="button" disabled={busy} onClick={onClose} className="rounded p-1.5 text-[var(--text-muted)] hover:text-[var(--text)] disabled:opacity-40" aria-label="Закрыть"><X className="h-4 w-4" /></button>
        </header>
        <div className="space-y-5 p-4 sm:p-5">
          <TagGroup title="Жанры" values={genres} options={genreOptions} onChange={setGenres} />
          <TagGroup title="Платформы" values={platforms} options={platformOptions} onChange={setPlatforms} />
        </div>
        <footer className="flex justify-end gap-2 border-t border-white/10 p-4 sm:p-5">
          <button type="button" disabled={busy} onClick={onClose} className="rounded-md border border-white/15 px-3 py-1.5 text-sm text-[var(--text)] hover:bg-white/5 disabled:opacity-40">Отмена</button>
          <button type="button" disabled={busy} onClick={() => void save()} className="rounded-md bg-[var(--accent)] px-3 py-1.5 text-sm font-medium text-black hover:opacity-90 disabled:opacity-40">{busy ? 'Сохранение…' : 'Сохранить'}</button>
        </footer>
      </section>
    </div>
  )
}

export function GameTagsEditModal({
  gameId,
  gameName,
  onClose,
}: {
  gameId: number
  gameName: string
  onClose: () => void
}) {
  const tagsQuery = useQuery({ queryKey: ['games', 'tags', gameId], queryFn: () => getGameTags(gameId) })
  const genresQuery = useQuery({ queryKey: ['meta', 'genres'], queryFn: () => listTaxonomyOptions('genres'), staleTime: 60 * 60_000 })
  const platformsQuery = useQuery({ queryKey: ['meta', 'platforms'], queryFn: () => listTaxonomyOptions('platforms'), staleTime: 60 * 60_000 })
  const loading = tagsQuery.isLoading || genresQuery.isLoading || platformsQuery.isLoading

  if (loading) return <div className="fixed inset-0 z-[95] flex items-center justify-center bg-black/70 p-3"><section className="w-full max-w-lg rounded-xl border border-white/10 bg-[var(--card-bg)] p-5 text-sm text-[var(--text-muted)]">Загрузка тегов…</section></div>
  if (tagsQuery.isError || !tagsQuery.data) return <div className="fixed inset-0 z-[95] flex items-center justify-center bg-black/70 p-3"><section className="w-full max-w-lg rounded-xl border border-white/10 bg-[var(--card-bg)] p-5 text-sm text-red-300">Не удалось загрузить теги. <button type="button" onClick={onClose} className="underline">Закрыть</button></section></div>
  return <GameTagsEditContent gameId={gameId} gameName={gameName} initialGenres={tagsQuery.data.genres} initialPlatforms={tagsQuery.data.platforms} genreOptions={(genresQuery.data ?? []).map((item) => item.name)} platformOptions={(platformsQuery.data ?? []).map((item) => item.name)} onClose={onClose} />
}
