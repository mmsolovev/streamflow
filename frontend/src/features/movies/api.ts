import { api } from '@/api/client'
import type { MovieView, MoviesPage } from '@/api/types'

export interface MovieInput {
  viewed_at: string
  title: string
  original_title?: string
  year?: number
  kind: 'movie' | 'series'
  series_title?: string
  series_original_title?: string
  season_number?: number
  episode_number?: number
  kinopoisk_rating?: number
  imdb_rating?: number
  url?: string
  recordings?: string[]
  tags?: string[]
}

export function listMovies(params: Record<string, unknown>): Promise<MoviesPage> {
  return api.get<MoviesPage>('/movies', { params }).then((response) => response.data)
}

export function listMovieFilters(): Promise<{ tags: string[]; kinds: string[] }> {
  return api.get('/movies/filters').then((response) => response.data)
}

export function createMovie(body: MovieInput): Promise<MovieView> {
  return api.post<MovieView>('/movies', body).then((response) => response.data)
}

export function updateMovie(id: number, body: MovieInput): Promise<MovieView> {
  return api.patch<MovieView>(`/movies/${id}`, body).then((response) => response.data)
}

export function deleteMovie(id: number): Promise<void> {
  return api.delete(`/movies/${id}`).then(() => undefined)
}
