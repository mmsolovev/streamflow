import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { getHistory, getState, updateGame, type Snapshot, type Update } from './api'
import type { State } from './model'

const key = ['lotto']

export function useLottoState() {
  const client = useQueryClient()
  return useQuery({
    queryKey: key,
    queryFn: ({ signal }) => getState(signal, client.getQueryData<Snapshot>(key)),
    refetchInterval: (q) =>
      ['open', 'playing'].includes(q.state.data?.status ?? '') ? 2000 : 5000,
  })
}

export function useLottoHistory(before?: number) {
  return useQuery({
    queryKey: [...key, 'history', before],
    enabled: before !== undefined,
    queryFn: ({ signal }) => getHistory(before, signal),
    refetchInterval: 5000,
  })
}

export function useLottoUpdate(roundId: State['round_id']) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: Update) => updateGame(roundId, body),
    onMutate: () => client.cancelQueries({ queryKey: key }),
    onSuccess: (data) => client.setQueryData(key, data),
    onSettled: () => client.invalidateQueries({ queryKey: key }),
  })
}
