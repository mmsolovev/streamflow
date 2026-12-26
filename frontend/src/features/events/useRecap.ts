import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { getAwards, getRecap, saveVideo } from './api'
import type { Recap } from './recap'

const key = ['events', 'ng2027']

export function useRecap() {
  return useQuery({ queryKey: key, queryFn: getRecap })
}

export function useClipAwards() {
  return useQuery({
    queryKey: [...key, 'clips'],
    queryFn: getAwards,
    retry: false,
    refetchInterval: 300000,
  })
}

export function useSaveVideo(onSaved: () => void) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: saveVideo,
    onSuccess: (video) => {
      client.setQueryData<Recap>(key, (old) => old && { ...old, ...video })
      onSaved()
    },
  })
}
