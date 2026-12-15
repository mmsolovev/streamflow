/**
 * DTO-типы.
 *
 * Основная часть выведена из сгенерированной OpenAPI-схемы
 * (`src/api/schema.d.ts`, команда `npm run gen:api`). Ручные типы — только там,
 * где у бэкенда нет `response_model` (health, meta, поиск игр).
 */
import type { components } from '@/api/schema'

type Schemas = components['schemas']

export type UserView = Schemas['UserView']
export type StreamerAuthStatus = Schemas['StreamerAuthStatus']
export type StreamerAuthorizationView = Schemas['StreamerAuthorizationView']

export type GameView = Schemas['GameView']
export type GameDetail = Schemas['GameDetail'] & { description_short?: string | null }
export type GameReviewLink = Schemas['GameReviewLink']
export type CurrentStreamGame = Schemas['CurrentStreamGame']
export type GameIGDBRefreshBody = Schemas['GameIGDBRefreshIn']
export type GameIGDBRefreshResult = Schemas['GameIGDBRefreshOut']
export type GameStream = Schemas['GameStream']
export type GameStreamsPage = Schemas['Page_GameStream_']
export type GameStateUpdateBody = Schemas['GameStateUpdateIn']
export type GameStateUpdateResult = Schemas['GameStateUpdateOut']

export type StreamView = Schemas['StreamView']
export type CurrentStreamView = Schemas['CurrentStreamView']
export type StreamParticipant = Schemas['StreamParticipant']
export type StreamParticipantAddBody = Schemas['StreamParticipantAddIn']
export type StreamParticipantActionResult = Schemas['StreamParticipantActionOut']
export type StreamParticipantDeleteResult = Schemas['StreamParticipantDeleteOut']
export type ReleaseView = Schemas['ReleaseView'] & { description_short?: string | null }
export type InterestUpdateBody = Schemas['InterestUpdateIn']
export type InterestUpdateResult = Schemas['InterestUpdateOut']

export type RecommendationView = Schemas['RecommendationView'] & { description_short?: string | null }
export type RecommendationAddBody = Schemas['RecommendationAddBody']
export type RecommendationActionResult = Schemas['RecommendationActionOut']
export type RecommendationDeleteResult = Schemas['RecommendationDeleteOut']
export type RecommendationSearchOut = Schemas['RecommendationSearchOut']
export type GameCandidate = Schemas['GameCandidate']
export type UserSuggestion = Schemas['UserSuggestion']
export type UsersPage = Schemas['Page_UserSuggestion_']
export type ChannelInfo = Schemas['ChannelInfo']
export type HltbView = Schemas['HltbView']
export type HltbPage = Schemas['Page_HltbView_']
export type HltbLookup = Schemas['HltbLookupOut']
export type HltbAddResult = Schemas['HltbAddOut']

export type BotCommandView = Schemas['BotCommandView']
export type BotCommandDetailView = Schemas['BotCommandDetailView']
export type BotCommandsPage = Schemas['Page_BotCommandView_']
export type BotCommandCreateBody = Schemas['BotCommandCreateIn']

export type GamesPage = Schemas['Page_GameView_']
export type StreamsPage = Schemas['Page_StreamView_']
export type ClipView = Schemas['ClipView']
export type RecordingView = Schemas['backend__schemas__media__RecordingView'] & { source?: string }
export type MediaFilterOptions = Schemas['MediaFilterOptions']
export type MediaFilterOption = Schemas['MediaFilterOption']
export type SocialLinkView = Schemas['SocialLinkView']
export type ClipsPage = Schemas['Page_ClipView_']
export type RecordingsPage = Schemas['Page_RecordingView_']
export type ReleasesPage = Schemas['Page_ReleaseView_']
export type RecommendationsPage = Schemas['Page_RecommendationView_']

export interface MovieView {
  id: number
  viewed_at: string
  title: string
  original_title?: string | null
  year?: number | null
  kind: 'movie' | 'series'
  series_title?: string | null
  series_original_title?: string | null
  season_number?: number | null
  episode_number?: number | null
  kinopoisk_rating?: number | null
  imdb_rating?: number | null
  url?: string | null
  tags: string[]
  recordings: string[]
}

export interface MovieGroupView extends MovieView {
  group_key: string
  episode_count: number
  episodes: MovieView[]
}

export interface MoviesPage {
  items: MovieGroupView[]
  total: number
  total_all?: number | null
  limit: number
  offset: number
  aggregates?: { movie: number; series: number } | null
}

/* --- Ручные типы (нет response_model на бэкенде) ----------------------- */

export interface Health {
  status: string
  database: string
}

export interface GameSearchMatch {
  name: string
  streams_count: number
  last_stream: string | null
  hours: number
  rank: number
  liked: boolean
  completed: boolean
}

export interface GameSearchResult {
  query: string
  match: GameSearchMatch | null
}
