import { api } from '@/api/client'

export interface SevenTvStatus {
  enabled: boolean
  seventv_token_connected: boolean
  streamer_token_connected: boolean
  emote_set_id: string | null
  pool_size: number
  pool_active: number
  reward_cost: number
  reward_configured: boolean
}

export async function getSevenTvStatus(): Promise<SevenTvStatus> {
  const { data } = await api.get<SevenTvStatus>('/7tv/status')
  return data
}

export async function updateSevenTvStatus(enabled: boolean): Promise<SevenTvStatus> {
  const { data } = await api.patch<SevenTvStatus>('/7tv/status', { enabled })
  return data
}

export async function updateSevenTvSettings(
  values: { emote_set_id?: string | null; pool_size?: number; reward_cost?: number },
): Promise<SevenTvStatus> {
  const { data } = await api.patch<SevenTvStatus>('/7tv/settings', values)
  return data
}
