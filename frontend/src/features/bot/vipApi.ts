import { api } from '@/api/client'

import type { components } from '@/api/schema'

export type VipStealStatus = components['schemas']['VipStealStatus']
export type VipMember = components['schemas']['VipMember']

export async function getVipRoster(signal: AbortSignal) {
  const { data } = await api.get<components['schemas']['VipRoster']>('/vip/members', {
    signal,
  })
  return data
}

export async function getVipStealStatus(): Promise<VipStealStatus> {
  const { data } = await api.get<VipStealStatus>('/vip/status')
  return data
}

export async function updateVipStealStatus(enabled: boolean): Promise<VipStealStatus> {
  const { data } = await api.patch<VipStealStatus>('/vip/status', { enabled })
  return data
}

export async function updateVipStealSettings(
  values: components['schemas']['VipStealSettingsUpdate'],
): Promise<VipStealStatus> {
  const { data } = await api.patch<VipStealStatus>('/vip/settings', values)
  return data
}
