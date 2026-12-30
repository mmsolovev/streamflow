import { X } from 'lucide-react'

import { FilterLabel, type FilterOption } from '@/components/ui/FilterMenu'

export function ActiveFilters({
  options,
  active,
  onRemove,
  onClear,
}: {
  options: FilterOption[]
  active: string[]
  onRemove: (key: string) => void
  onClear: () => void
}) {
  if (!active.length) return null
  const labels = new Map(options.map((option) => [option.key, option.label]))
  return (
    <div className="flex max-w-full flex-wrap items-center justify-end gap-2 text-xs">
      <span className="text-[var(--text-muted)]">Фильтры:</span>
      {active.map((key) => (
        <button key={key} type="button" onClick={() => onRemove(key)} className="inline-flex max-w-60 items-center gap-1 rounded-full border border-[var(--accent)]/50 bg-[var(--accent)]/10 px-2.5 py-1 text-[var(--accent)] transition-colors hover:bg-[var(--accent)]/20" title="Убрать фильтр">
          <span className="truncate"><FilterLabel option={{key,label:labels.get(key) ?? key}} /></span><X className="h-3.5 w-3.5 shrink-0" />
        </button>
      ))}
      <button type="button" onClick={onClear} className="px-1 text-[var(--text-muted)] underline decoration-white/20 underline-offset-2 hover:text-[var(--text)]">Сбросить всё</button>
    </div>
  )
}
