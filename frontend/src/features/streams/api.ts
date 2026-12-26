import { api } from '@/api/client'
import type {
  CurrentStreamView,
  StreamParticipantActionResult,
  StreamParticipantDeleteResult,
  StreamsPage,
} from '@/api/types'

export interface StreamsListParams {
  search?: string
  sort?: string
  direction?: 'asc' | 'desc'
  filters?: string[]
  date?: string
  stream_id?: number
  limit: number
  offset: number
}

/** Список стримов: поиск, фильтры, сортировка и пагинация — на сервере. */
export function listStreams(params: StreamsListParams): Promise<StreamsPage> {
  return api.get<StreamsPage>('/streams', { params }).then((response) => response.data)
}

/** Текущий эфир из активной runtime-сессии, обновляется без записи в историю. */
export function getCurrentStream(): Promise<CurrentStreamView | null> {
  return api
    .get<CurrentStreamView | null>('/streams/current')
    .then((response) => response.data)
}

export interface StreamParticipantFilter {
  login: string
  label: string
}

export interface StreamsFilterOptions {
  tags: string[]
  dates: string[]
  participants: StreamParticipantFilter[]
}

export interface StreamTags {
  stream_id: number
  stream_title: string
  tags: string[]
  overrides: { name: string; decision: 'include' | 'exclude' | 'legacy' }[]
}

/** Доступные значения тегов, дат и участников — для меню фильтров. */
export function listStreamsFilterOptions(): Promise<StreamsFilterOptions> {
  return api
    .get<StreamsFilterOptions>('/streams/filters')
    .then((response) => response.data)
}

export function getStreamTags(streamId: number): Promise<StreamTags> {
  return api.get<StreamTags>(`/streams/${streamId}/tags`).then((response) => response.data)
}

export function updateStreamTags(streamId: number, tags: string[], expected: string[], reset: string[]): Promise<StreamTags> {
  return api.patch<StreamTags>(`/streams/${streamId}/tags`, {
    tags, expected_tags: expected, reset_tags: reset,
  }).then((response) => response.data)
}

export function listStreamTagOptions(): Promise<{ id: number; name: string; slug: string | null; abbreviation: string | null }[]> {
  return api.get<{ items: { id: number; name: string; slug: string | null; abbreviation: string | null }[] }>('/meta/stream-tags').then((response) => response.data.items)
}

/** Добавить участника на стрим по логину Twitch. */
export function addStreamParticipant(
  streamId: number,
  userLogin: string,
): Promise<StreamParticipantActionResult> {
  return api
    .post<StreamParticipantActionResult>(`/streams/${streamId}/participants`, {
      user_login: userLogin,
    })
    .then((response) => response.data)
}

/** Удалить участника со стрима. */
export function deleteStreamParticipant(
  streamId: number,
  userId: number,
): Promise<StreamParticipantDeleteResult> {
  return api
    .delete<StreamParticipantDeleteResult>(
      `/streams/${streamId}/participants/${userId}`,
    )
    .then((response) => response.data)
}
