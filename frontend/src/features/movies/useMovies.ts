import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { createMovie, deleteMovie, listMovieFilters, listMovies, updateMovie } from './api'
import type { MovieInput } from './api'

export function useMovies(params: Record<string, unknown>) {
  return useQuery({ queryKey: ['movies', params], queryFn: () => listMovies(params), placeholderData: (old) => old })
}
export function useMovieFilters() {
  return useQuery({ queryKey: ['movies', 'filters'], queryFn: listMovieFilters, staleTime: 3600000 })
}
function mutationOptions(fn: (input: MovieInput & { id?: number }) => Promise<unknown>) {
  return { mutationFn: fn, onSuccess: () => undefined, onError: (error: Error) => toast.error(error.message) }
}
export function useCreateMovie() { const qc = useQueryClient(); return useMutation({ ...mutationOptions(createMovie), onSuccess: () => { void qc.invalidateQueries({ queryKey: ['movies'] }); toast.success('Запись добавлена') } }) }
export function useUpdateMovie() { const qc = useQueryClient(); return useMutation({ mutationFn: ({ id, ...body }: MovieInput & { id: number }) => updateMovie(id, body), onSuccess: () => { void qc.invalidateQueries({ queryKey: ['movies'] }); toast.success('Запись сохранена') }, onError: (error: Error) => toast.error(error.message) }) }
export function useDeleteMovie() { const qc = useQueryClient(); return useMutation({ mutationFn: deleteMovie, onSuccess: () => { void qc.invalidateQueries({ queryKey: ['movies'] }); toast.success('Запись удалена') }, onError: (error: Error) => toast.error(error.message) }) }
