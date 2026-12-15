import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import {
  getSevenTvStatus,
  updateSevenTvSettings,
  updateSevenTvStatus,
} from '@/features/bot/seventvApi'
import { useAuth } from '@/features/auth/context'

export function useSevenTvStatus() {
  const { isAdmin } = useAuth()
  return useQuery({
    queryKey: ['seventv', 'status'],
    queryFn: getSevenTvStatus,
    enabled: isAdmin,
    staleTime: 15_000,
  })
}

export function useUpdateSevenTvStatus() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: updateSevenTvStatus,
    onSuccess: (status) => {
      queryClient.setQueryData(['seventv', 'status'], status)
      toast.success(status.enabled ? 'Механика 7TV включена.' : 'Механика 7TV выключена.')
    },
    onError: (error: Error) => toast.error(error.message),
  })
}

export function useUpdateSevenTvSettings() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: updateSevenTvSettings,
    onSuccess: (status) => {
      queryClient.setQueryData(['seventv', 'status'], status)
      toast.success('Настройки 7TV сохранены.')
    },
    onError: (error: Error) => toast.error(error.message),
  })
}
