import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import {
  getVipStealStatus,
  updateVipStealSettings,
  updateVipStealStatus,
} from '@/features/bot/vipApi'
import { useAuth } from '@/features/auth/context'

export function useVipStealStatus() {
  const { isAdmin } = useAuth()
  return useQuery({
    queryKey: ['vip-steal', 'status'],
    queryFn: getVipStealStatus,
    enabled: isAdmin,
    staleTime: 15_000,
    refetchInterval: 60_000,
  })
}

export function useUpdateVipStealStatus() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: updateVipStealStatus,
    onSuccess: (status) => {
      queryClient.setQueryData(['vip-steal', 'status'], status)
      toast.success(status.enabled ? 'Механика VIP включена.' : 'Механика VIP выключена.')
    },
    onError: (error: Error) => toast.error(error.message),
  })
}

export function useUpdateVipStealSettings() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: updateVipStealSettings,
    onSuccess: (status) => {
      queryClient.setQueryData(['vip-steal', 'status'], status)
      toast.success('Настройки VIP сохранены.')
    },
    onError: (error: Error) => toast.error(error.message),
  })
}
