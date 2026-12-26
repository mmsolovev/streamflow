import { api } from '@/api/client'
import { sandbox, type Action, type Decision, type HistoryPage, type Prize, type State } from './model'

const path = '/interactive/lotto'
export type Snapshot = State & { etag?: string }
export type Update = Action | Prize | Decision | { count: number }

export async function getState(signal: AbortSignal, previous?: Snapshot): Promise<Snapshot> {
  const response = await api.get<State>(path, {
    signal,
    headers: previous?.etag ? { 'If-None-Match': previous.etag } : {},
    validateStatus: (status) => status === 200 || (status === 304 && !!previous),
  })
  if (response.status === 304 && previous) return previous
  return { ...response.data, etag: response.headers.etag }
}

export async function getHistory(before: number | undefined, signal: AbortSignal) {
  return (await api.get<HistoryPage>(path + '/history', { params: { before }, signal })).data
}

export async function updateGame(roundId: State['round_id'], body: Update) {
  if (sandbox && 'count' in body) {
    return (await api.post<State>(
      '/lotto/fill',
      { round_id: roundId, count: body.count },
      { baseURL: '/api/sandbox' },
    )).data
  }
  const suffix = 'decision' in body ? '/vip/decision' : 'ticket_id' in body ? '/vip' : ''
  return (await api.post<State>(path + suffix, body)).data
}
