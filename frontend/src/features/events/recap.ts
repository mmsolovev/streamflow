import type { components } from '@/api/schema'

export type Recap = components['schemas']['YearRecap']
export const number = (n: number | null) => n?.toLocaleString('ru-RU') ?? '—'
export const time = (minutes: number) =>
  [
    minutes >= 60 && number(Math.floor(minutes / 60)) + ' ч',
    (minutes % 60 || !minutes) && (minutes % 60) + ' мин',
  ]
    .filter(Boolean)
    .join(' ')
