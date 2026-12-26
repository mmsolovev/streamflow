import type { ReactNode } from 'react'

export function Field({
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

export const inputClass =
  'w-full rounded-md border border-white/10 bg-black/20 px-2.5 py-1.5 text-sm text-[var(--text)] outline-none transition-colors focus:border-[var(--accent)]'
