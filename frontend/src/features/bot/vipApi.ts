import { api } from '@/api/client'

export interface VipStealStatus {
  enabled: boolean
  token_connected: boolean
  pool_size: number
  pool_active: number
  mode: 'fill' | 'steal' | string
  base_reward_cost: number
  steal_costs: Record<string, number>
  timeouts: Record<string, number>
}

export type VipStealSettings = Omit<VipStealStatus, 'enabled' | 'token_connected' | 'pool_active' | 'mode'>

export async function getVipStealStatus(): Promise<VipStealStatus> {
  const { data } = await api.get<VipStealStatus>('/vip/status')
  return data
}

export async function updateVipStealStatus(enabled: boolean): Promise<VipStealStatus> {
  const { data } = await api.patch<VipStealStatus>('/vip/status', { enabled })
  return data
}

export async function updateVipStealSettings(
  values: Record<string, number>,
): Promise<VipStealStatus> {
  const { data } = await api.patch<VipStealStatus>('/vip/settings', values)
  return data
}
