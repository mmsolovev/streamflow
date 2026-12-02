import { Check, Heart } from 'lucide-react'
import { cn } from '@/lib/cn'

export function FlagToggle({ value, onChange, label, disabled = false, busy = false, variant = 'check' }: {
  value: boolean
  onChange?: (next: boolean) => void
  label: string
  disabled?: boolean
  busy?: boolean
  variant?: 'check' | 'heart' | 'switch'
}) {
  const readOnly = !onChange
  if (variant === 'switch') {
    const control = <span className={cn('relative block h-5 w-9 rounded-full', value ? 'bg-[var(--accent)]/70' : 'bg-white/15')}><span className={cn('absolute top-0.5 h-4 w-4 rounded-full bg-white shadow', value ? 'left-4' : 'left-0.5')} /></span>
    if (readOnly) return <span title={label} aria-label={label}>{control}</span>
    return <button type="button" title={label} aria-label={label} aria-pressed={value} disabled={disabled || busy} onClick={(event) => { event.stopPropagation(); onChange(!value) }} className={cn(disabled || busy ? 'cursor-wait opacity-60' : 'hover:opacity-90')}>{control}</button>
  }
  const icon = variant === 'heart' ? <Heart className={cn('h-4 w-4', value && 'fill-red-400 text-red-400')} /> : value ? <Check className="h-4 w-4 text-green-400" /> : <span className="block h-4 w-4 rounded-[4px] border border-white/20" />
  if (readOnly) return <span title={label} aria-label={label}>{icon}</span>
  return <button type="button" title={label} aria-label={label} aria-pressed={value} disabled={disabled || busy} onClick={(event) => { event.stopPropagation(); onChange(!value) }} className={cn('rounded-md p-1 transition-colors', disabled || busy ? 'cursor-wait opacity-60' : 'hover:bg-white/10')}>{icon}</button>
}
