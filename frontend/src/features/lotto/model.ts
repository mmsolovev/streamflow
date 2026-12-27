import type { components } from '@/api/schema'

export type State = components['schemas']['LottoState']
export type HistoryPage = components['schemas']['LottoHistory']
export type Action = components['schemas']['LottoAction']
export type Prize = components['schemas']['LottoPrize']
export type Decision = components['schemas']['LottoVipDecision']
export const sandbox = import.meta.env.MODE === 'sandbox'
export const date = (value: string) =>
  new Date(value + 'Z').toLocaleString('ru-RU', {
    dateStyle: 'short',
    timeStyle: 'short',
  })
