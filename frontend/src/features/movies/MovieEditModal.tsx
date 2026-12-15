import { useState } from 'react'
import { Check, Film, Link2, X } from 'lucide-react'

import type { MovieView } from '@/api/types'
import { Modal } from '@/components/ui/Modal'
import type { MovieInput } from './api'

const inputClass =
  'mt-1.5 min-h-11 w-full rounded-lg border border-white/15 bg-[var(--section-bg)] px-3 py-2.5 text-sm text-[var(--text)] outline-none transition-colors placeholder:text-[var(--text-muted)] focus:border-[var(--accent)] focus:ring-1 focus:ring-[var(--accent)]'
const labelClass = 'text-[11px] font-semibold uppercase tracking-wide text-[var(--text-muted)] sm:text-xs'

const initial = (movie?: MovieView): MovieInput => ({
  viewed_at: movie?.viewed_at?.slice(0, 10) ?? new Date().toISOString().slice(0, 10),
  title: movie?.title ?? '', original_title: movie?.original_title ?? undefined,
  year: movie?.year ?? undefined, kind: movie?.kind ?? 'movie',
  series_title: movie?.series_title ?? undefined, series_original_title: movie?.series_original_title ?? undefined,
  season_number: movie?.season_number ?? undefined,
  episode_number: movie?.episode_number ?? undefined, kinopoisk_rating: movie?.kinopoisk_rating ?? undefined,
  imdb_rating: movie?.imdb_rating ?? undefined, recordings: movie?.recordings ?? (movie?.url ? [movie.url] : []),
  tags: movie?.tags ?? [],
})

export function MovieEditModal({ movie, onClose, onSave, busy }: { movie?: MovieView; onClose: () => void; onSave: (value: MovieInput) => void; busy: boolean }) {
  const [form, setForm] = useState<MovieInput>(initial(movie))

  const setText = (key: keyof MovieInput, value: string) => setForm((old) => ({ ...old, [key]: value || undefined }))
  const setNumber = (key: keyof MovieInput, value: string) => setForm((old) => ({ ...old, [key]: value ? Number(value) : undefined }))
  const recordingsText = (form.recordings ?? []).join('\n')
  const tagsText = (form.tags ?? []).join(', ')

  return (
    <Modal onClose={onClose} busy={busy} labelledBy="movie-edit-title" className="contents">
      <form onSubmit={(event) => { event.preventDefault(); onSave({ ...form, title: form.title.trim() }) }} className="my-auto flex max-h-[calc(100dvh-1rem)] w-full max-w-3xl flex-col overflow-hidden rounded-xl border border-[color-mix(in_srgb,var(--accent)_45%,transparent)] bg-[var(--card-bg)] shadow-2xl shadow-black/50 sm:max-h-[calc(100dvh-3rem)] sm:rounded-2xl">
        <header className="flex shrink-0 items-start justify-between gap-3 border-b border-white/10 bg-white/[0.03] px-3 py-3 sm:gap-4 sm:px-6 sm:py-4">
          <div className="flex min-w-0 items-center gap-2.5 sm:gap-3"><span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[var(--accent)]/15 text-[var(--accent)] sm:h-10 sm:w-10 sm:rounded-xl"><Film className="h-4 w-4 sm:h-5 sm:w-5" /></span><div className="min-w-0"><h2 id="movie-edit-title" className="font-social text-xs uppercase tracking-wide text-[var(--text)] sm:text-sm">{movie ? 'Редактирование фильма' : 'Добавление фильма'}</h2><p className="mt-1 line-clamp-2 text-[11px] leading-4 text-[var(--text-muted)] sm:text-xs">Заполните основные сведения, оценки, теги и ссылки на записи.</p></div></div>
          <button type="button" disabled={busy} onClick={onClose} className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg text-[var(--text-muted)] transition-colors hover:bg-white/10 hover:text-[var(--text)] disabled:opacity-40" aria-label="Закрыть"><X className="h-5 w-5" /></button>
        </header>

        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto overscroll-contain px-3 py-4 sm:px-6 sm:py-5">
          <section className="space-y-3"><h3 className="border-b border-white/10 pb-2 text-sm font-semibold text-[var(--text)]">Основные сведения</h3>
            <div className="grid gap-3 sm:grid-cols-2"><label className={labelClass}>Дата просмотра<input required type="date" value={form.viewed_at.slice(0, 10)} onChange={(event) => setText('viewed_at', event.target.value)} className={inputClass} /></label><label className={labelClass}>Тип<select value={form.kind} onChange={(event) => setForm((old) => ({ ...old, kind: event.target.value as MovieInput['kind'] }))} className={inputClass}><option value="movie">Фильм</option><option value="series">Сериал / серия</option></select></label></div>
            <label className={labelClass}>Название<input required value={form.title} onChange={(event) => setText('title', event.target.value)} className={inputClass} placeholder="Например, Исчезнувшая в звёздах" /></label>
            <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_130px]"><label className={labelClass}>Оригинальное название<input value={form.original_title ?? ''} onChange={(event) => setText('original_title', event.target.value)} className={inputClass} placeholder="Original title" /></label><label className={labelClass}>Год<input type="number" min="1800" max="2200" value={form.year ?? ''} onChange={(event) => setNumber('year', event.target.value)} className={inputClass} placeholder="2026" /></label></div>
          </section>

          {form.kind === 'series' ? <section className="space-y-3"><h3 className="border-b border-white/10 pb-2 text-sm font-semibold text-[var(--text)]">Данные серии</h3><div className="grid gap-3 sm:grid-cols-2"><label className={labelClass}>Название сериала<input value={form.series_title ?? ''} onChange={(event) => setText('series_title', event.target.value)} className={inputClass} placeholder="Например, Остаться в живых" /></label><label className={labelClass}>Оригинальное название сериала<input value={form.series_original_title ?? ''} onChange={(event) => setText('series_original_title', event.target.value)} className={inputClass} placeholder="Например, Lost" /></label></div><div className="grid gap-3 sm:grid-cols-2"><label className={labelClass}>Сезон<input type="number" min="1" value={form.season_number ?? ''} onChange={(event) => setNumber('season_number', event.target.value)} className={inputClass} /></label><label className={labelClass}>Серия<input type="number" min="1" value={form.episode_number ?? ''} onChange={(event) => setNumber('episode_number', event.target.value)} className={inputClass} /></label></div></section> : null}

          <section className="space-y-3"><h3 className="border-b border-white/10 pb-2 text-sm font-semibold text-[var(--text)]">Оценки</h3><div className="grid gap-3 sm:grid-cols-2"><label className={labelClass}>Кинопоиск<input type="number" min="0" max="10" step="0.1" value={form.kinopoisk_rating ?? ''} onChange={(event) => setNumber('kinopoisk_rating', event.target.value)} className={inputClass} placeholder="8.5" /></label><label className={labelClass}>IMDb<input type="number" min="0" max="10" step="0.01" value={form.imdb_rating ?? ''} onChange={(event) => setNumber('imdb_rating', event.target.value)} className={inputClass} placeholder="8.25" /></label></div></section>

          <section className="space-y-3"><h3 className="border-b border-white/10 pb-2 text-sm font-semibold text-[var(--text)]">Записи и теги</h3>
            <label className={labelClass}><span className="flex items-center gap-1.5"><Link2 className="h-3.5 w-3.5" />Ссылки на записи</span><textarea rows={3} value={recordingsText} onChange={(event) => setForm((old) => ({ ...old, recordings: event.target.value.split(/\r?\n/).map((value) => value.trim()).filter(Boolean) }))} className={`${inputClass} resize-y`} placeholder="Одна ссылка в каждой строке" /><span className="mt-1 block text-xs font-normal normal-case tracking-normal text-[var(--text-muted)]">Можно добавить несколько ссылок. Одна ссылка может использоваться у нескольких фильмов.</span></label>
            <label className={labelClass}>Теги<textarea rows={2} value={tagsText} onChange={(event) => setForm((old) => ({ ...old, tags: event.target.value.split(',').map((value) => value.trim()).filter(Boolean) }))} className={`${inputClass} resize-y`} placeholder="Фильм, Ужасы, Пересмотр" /><span className="mt-1 block text-xs font-normal normal-case tracking-normal text-[var(--text-muted)]">Разделяйте теги запятыми. Тег «Фильм» или «Сериал» добавится автоматически.</span></label>
          </section>
        </div>

        <footer className="flex shrink-0 flex-col-reverse gap-2 border-t border-white/10 bg-white/[0.02] px-3 py-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))] sm:flex-row sm:justify-end sm:px-6 sm:py-4 sm:pb-4"><button type="button" disabled={busy} onClick={onClose} className="min-h-11 rounded-lg border border-white/15 px-4 py-2 text-sm text-[var(--text)] transition-colors hover:bg-white/5 disabled:opacity-40">Отмена</button><button type="submit" disabled={busy || !form.title.trim()} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-black transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"><Check className="h-4 w-4" />{busy ? 'Сохранение…' : 'Сохранить фильм'}</button></footer>
      </form>
    </Modal>
  )
}
