export interface PostEditSettings {
  enabled: boolean
  delay_seconds: number
  header: string
  item: string
  separator: string
  footer: string
  link_label: string
  updated_at: string | null
}

export interface PostEditRun {
  id: number
  stream_id: string
  stream_title: string | null
  stream_started_at: string | null
  stream_ended_at: string | null
  announcement_id: number | null
  recording_id: number | null
  twitch_video_id: string | null
  recordings: RecordingView[]
  status: string
  vod_url: string | null
  last_error: string | null
  activity_since?: string | null
  selected_by_admin: boolean
  check_at: string | null
  applied_at: string | null
  undone_at: string | null
}

export interface RecordingView {
  id: number
  url: string
  twitch_video_id: string | null
  twitch_stream_id: string | null
  title: string | null
  duration_minutes: number | null
  recorded_at: string | null
  is_available: boolean
}

export interface AnnouncementBinding {
  job_id: number
  stream_id: string
  stream_db_id: number | null
  stream_title: string | null
  stream_started_at: string | null
  stream_ended_at: string | null
  status: string
  recordings: RecordingView[]
}

export interface AnnouncementOption {
  id: number
  message_id: number
  posted_at: string
  media_kind: string | null
  status: string
  manually_edited: boolean
  preview: string
  link_urls: string[]
  original_text: string | null
  current_text: string | null
  original_html: string | null
  current_html: string | null
  image_url: string | null
  binding_count: number
  bindings: AnnouncementBinding[]
}

export interface PostEditPreview {
  text: string
  html: string
  media_kind: string | null
  image_url: string | null
  character_count: number
  character_limit: number
  is_sample: boolean
  vod_urls: string[]
}

export interface PostEditOperation {
  id: number
  job_id: number
  announcement_id: number
  kind: string
  status: string
  before_text: string | null
  after_text: string | null
  before_urls: string[]
  after_urls: string[]
  error: string | null
  created_at: string | null
  applied_at: string | null
}

export interface PostStreamState {
  version: string
  settings: PostEditSettings
  target: PostEditRun | null
  runs: PostEditRun[]
  announcements: AnnouncementOption[]
  preview: PostEditPreview
  operations: PostEditOperation[]
  runs_total: number
  announcements_total: number
  runs_offset: number
  runs_limit: number
  announcements_offset: number
  announcements_limit: number
  announcement_search: string | null
}

export interface VodCheckResult {
  available: boolean
  run_id: number | null
  stream_id: string | null
  recording_id: number | null
  twitch_video_id: string | null
  vod_url: string | null
  duration_minutes: number | null
  error: string | null
  checked_at: string
}

export interface ActionAccepted {
  accepted: boolean
  message: string
  run_id?: number | null
}

export interface TemplatePreviewInput {
  run_id: number
  header: string
  item: string
  separator: string
  footer: string
  link_label: string
}
