import type { ReactNode } from 'react'
import { cn } from '@/lib/cn'
import { Modal } from '@/components/ui/Modal'

/**
 * Простой модальный диалог подтверждения (тёмный фон, Escape/фон — отмена).
 * Кнопка подтверждения — красная (деструктивное действие).
 */
export function ConfirmDialog({
  open,
  title,
  message,
  confirmLabel = 'Удалить',
  onConfirm,
  onCancel,
  busy = false,
}: {
  open: boolean
  title: string
  message?: ReactNode
  confirmLabel?: string
  onConfirm: () => void
  onCancel: () => void
  busy?: boolean
}) {
  if (!open) return null

  return (
    <Modal onClose={onCancel} busy={busy} labelledBy="confirm-dialog-title" className="w-full max-w-sm overflow-hidden rounded-lg border border-white/10 bg-[var(--card-bg)] shadow-xl shadow-black/40">
        <div className="px-5 py-4">
          <h2 id="confirm-dialog-title" className="text-sm font-medium text-[var(--text)]">{title}</h2>
          {message ? (
            <p className="mt-2 text-sm leading-snug text-[var(--text-muted)]">
              {message}
            </p>
          ) : null}
        </div>
        <div className="flex justify-end gap-2 border-t border-white/10 px-5 py-3">
          <button
            type="button"
            onClick={onCancel}
            className="rounded-md border border-white/15 px-3 py-1.5 text-sm text-[var(--text)] transition-colors hover:bg-white/5"
          >
            Отмена
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={onConfirm}
            className={cn(
              'rounded-md bg-red-500/90 px-3 py-1.5 text-sm font-medium text-white',
              'transition-colors hover:bg-red-500 disabled:opacity-40',
            )}
          >
            {confirmLabel}
          </button>
        </div>
    </Modal>
  )
}
