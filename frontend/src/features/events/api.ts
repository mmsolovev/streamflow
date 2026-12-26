import { api } from '@/api/client'
import type { components } from '@/api/schema'
import type { Recap } from './recap'

const path = '/events/ng2027'

export async function getRecap() {
  return (await api.get<Recap>(path)).data
}

export async function getAwards() {
  return (await api.get<components['schemas']['ClipAwards']>(path + '/clips')).data
}

export async function saveVideo(url: string | null) {
  return (await api.patch<components['schemas']['Video']>(path + '/video', { url })).data
}
