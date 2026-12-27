import { api } from '@/api/client'
import type {
  ActionAccepted,
  PostEditSettings,
  PostStreamState,
  TemplatePreviewInput,
  VodCheckResult,
  PostEditPreview,
} from './types'

const BASE = '/admin/telegram/post-stream'

export async function getPostStreamVersion(runId: number | null, signal: AbortSignal) {
  const response = await api.get<{ version: string }>(`${BASE}/version`, {
    params: { run_id: runId ?? undefined },
    signal,
  })
  return response.data.version
}

export function getPostStream(
  runId?: number | null,
  params?: {
    runs_offset?: number
    runs_limit?: number
    announcements_offset?: number
    announcements_limit?: number
    announcement_search?: string
  },
  signal?: AbortSignal,
): Promise<PostStreamState> {
  return api
    .get<PostStreamState>(BASE, {
      params: { run_id: runId ?? undefined, ...params },
      signal,
    })
    .then((response) => response.data)
}

export function previewTemplate(body: TemplatePreviewInput, signal?: AbortSignal): Promise<PostEditPreview> {
  return api.post<PostEditPreview>(`${BASE}/preview`, body, { signal }).then((response) => response.data)
}

export function updateSettings(
  patch: Partial<PostEditSettings>,
): Promise<PostEditSettings> {
  return api
    .patch<PostEditSettings>(`${BASE}/settings`, patch)
    .then((response) => response.data)
}

export function resetSettings(): Promise<PostEditSettings> {
  return api
    .post<PostEditSettings>(`${BASE}/settings/reset`)
    .then((response) => response.data)
}

export function selectTarget(
  runId: number,
  announcementId: number,
): Promise<ActionAccepted> {
  return api
    .put<ActionAccepted>(`${BASE}/target`, {
      run_id: runId,
      announcement_id: announcementId,
    })
    .then((response) => response.data)
}

export function publishNow(runId: number): Promise<ActionAccepted> {
  return api
    .post<ActionAccepted>(`${BASE}/publish`, { run_id: runId })
    .then((response) => response.data)
}

export function undoEdit(runId: number): Promise<ActionAccepted> {
  return api
    .post<ActionAccepted>(`${BASE}/undo`, { run_id: runId })
    .then((response) => response.data)
}

export function restoreOriginal(runId: number): Promise<ActionAccepted> {
  return api
    .post<ActionAccepted>(`${BASE}/restore`, { run_id: runId })
    .then((response) => response.data)
}

export type ReviewOutcome = 'applied' | 'not_applied' | 'manual'

export function reviewEdit(input: {
  run_id: number
  operation_id: number
  outcome: ReviewOutcome
}): Promise<ActionAccepted> {
  return api.post<ActionAccepted>(`${BASE}/review`, input).then((response) => response.data)
}

export function checkVod(runId: number): Promise<VodCheckResult> {
  return api
    .post<VodCheckResult>(`${BASE}/check-vod`, { run_id: runId })
    .then((response) => response.data)
}
