import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { X } from 'lucide-react'
import { toast } from 'sonner'

import type { HltbManualTimes } from '@/features/hltb/api'
import { useUpdateHltbManual } from '@/features/hltb/useHltb'

const FIELDS: Array<{ key: keyof HltbManualTimes; label: string }> = [
  { key: 'all_styles', label: 'Все стили' },
  { key: 'main_story', label: 'Сюжет' },
  { key: 'main_extra', label: 'Сюжет+Доп' },
  { key: 'completionist', label: 'Полное' },
  { key: 'coop', label: 'Кооп' },
  { key: 'multiplayer', label: 'Мультиплеер' },
]

type Draft = Record<keyof HltbManualTimes, string>

function toDraft(values: HltbManualTimes): Draft {
  return Object.fromEntries(
    FIELDS.map(({ key }) => [key, values[key] == null ? '' : String(values[key])]),
  ) as Draft
}

function parseDraft(draft: Draft): HltbManualTimes {
  const result = {} as HltbManualTimes
  for (const { key } of FIELDS) {
    const raw = draft[key].trim().replace(',', '.')
    if (!raw) {
      result[key] = null
      continue
    }
    const value = Number(raw)
    if (!Number.isFinite(value) || value < 0) {
      throw new Error(`Поле «${FIELDS.find((field) => field.key === key)?.label}» должно быть неотрицательным числом.`)
    }
    result[key] = value
  }
  return result
}

export function HltbEditModal({
  gameId,
  gameName,
  values,
  onClose,
}: {
  gameId: number
  gameName: string
  values: HltbManualTimes
  onClose: () => void
}) {
  const [draft, setDraft] = useState(() => toDraft(values))
  const update = useUpdateHltbManual()

  useEffect(() => {
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !update.isPending) onClose()
    }
    document.addEventListener('keydown', handleKey)
    return () => document.removeEventListener('keydown', handleKey)
  }, [onClose, update.isPending])

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (update.isPending) return
    let values: HltbManualTimes
    try {
      values = parseDraft(draft)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Проверьте введённые значения.')
      return
    }
    try {
      await update.mutateAsync({ gameId, values })
      onClose()
    } catch {
      // Ошибку показывает mutation.
    }
  }

  return (
    <div className="fixed inset-0 z-[95] flex items-center justify-center bg-black/70 p-3" onClick={() => !update.isPending && onClose()}>
      <section role="dialog" aria-modal="true" aria-labelledby="hltb-edit-title" onClick={(event) => event.stopPropagation()} className="w-full max-w-lg rounded-xl border border-white/10 bg-[var(--card-bg)] shadow-2xl">
        <header className="flex items-start justify-between gap-4 border-b border-white/10 p-4 sm:p-5">
          <div>
            <h2 id="hltb-edit-title" className="font-social text-sm uppercase">Ручное время HLTB</h2>
            <p className="mt-1 text-sm text-[var(--text-muted)]">{gameName}</p>
          </div>
          <button type="button" disabled={update.isPending} onClick={onClose} className="rounded p-1.5 text-[var(--text-muted)] hover:text-[var(--text)] disabled:opacity-40" aria-label="Закрыть">
            <X className="h-4 w-4" />
          </button>
        </header>
        <form onSubmit={submit}>
          <div className="grid grid-cols-1 gap-3 p-4 sm:grid-cols-2 sm:p-5">
            {FIELDS.map(({ key, label }) => (
              <label key={key} className="space-y-1">
                <span className="block text-xs uppercase tracking-wide text-[var(--text-muted)]">{label}</span>
                <input
                  type="text"
                  inputMode="decimal"
                  value={draft[key]}
                  onChange={(event) => setDraft((current) => ({ ...current, [key]: event.target.value }))}
                  placeholder="например, 12.5"
                  className="w-full rounded-md border border-white/15 bg-[var(--section-bg)] px-3 py-1.5 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
                />
              </label>
            ))}
          </div>
          <p className="px-4 pb-4 text-xs text-[var(--text-muted)] sm:px-5">Вводите часы: 1.5 = 1 ч 30 мин. Пустое поле очищает значение.</p>
          <footer className="flex justify-end gap-2 border-t border-white/10 p-4 sm:p-5">
            <button type="button" onClick={onClose} disabled={update.isPending} className="rounded-md border border-white/15 px-3 py-1.5 text-sm text-[var(--text)] hover:bg-white/5 disabled:opacity-40">Отмена</button>
            <button type="submit" disabled={update.isPending} className="rounded-md bg-[var(--accent)] px-3 py-1.5 text-sm font-medium text-black hover:opacity-90 disabled:opacity-40">{update.isPending ? 'Сохранение…' : 'Сохранить'}</button>
          </footer>
        </form>
      </section>
    </div>
  )
}
