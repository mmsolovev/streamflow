import { useState } from 'react'
import { toast } from 'sonner'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { X } from 'lucide-react'

import { Modal } from '@/components/ui/Modal'
import { TagGroup, GameTagsEditButton } from '@/features/games/GameTagsEditModal'
import { type StreamTags, getStreamTags, listStreamTagOptions, updateStreamTags } from '@/features/streams/api'

export { GameTagsEditButton as StreamTagsEditButton }

function StreamTagsEditContent({ streamId, streamTitle, initial, options, onClose }: { streamId: number; streamTitle: string; initial: StreamTags; options: string[]; onClose: () => void }) {
  const queryClient = useQueryClient()
  const [{ tags: initialTags, overrides = [] }] = useState(initial)
  const [tags, setTags] = useState(initialTags)
  const [reset, setReset] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const tagsChanged = reset.length > 0 || tags.length !== initialTags.length
    || tags.some((tag) => !initialTags.some((initial) => initial.toLowerCase() === tag.toLowerCase()))

  const save = async () => {
    setBusy(true)
    try {
      await updateStreamTags(streamId, tags, initialTags, reset)
      void queryClient.invalidateQueries({ queryKey: ['streams'] })
      toast.success('Теги стрима сохранены.')
      onClose()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Не удалось сохранить теги стрима.')
    } finally {
      setBusy(false)
    }
  }

  return <Modal onClose={onClose} busy={busy} className="max-h-[94vh] w-full max-w-2xl overflow-y-auto rounded-xl border border-white/10 bg-[var(--card-bg)] shadow-2xl">
      <header className="flex items-start justify-between gap-4 border-b border-white/10 p-4 sm:p-5"><div><h2 className="font-social text-sm uppercase">Редактирование тегов стрима</h2><p className="mt-1 text-sm text-[var(--text-muted)]">{streamTitle}</p></div><button type="button" disabled={busy} onClick={onClose} className="rounded p-1.5 text-[var(--text-muted)] hover:text-[var(--text)] disabled:opacity-40" aria-label="Закрыть"><X className="h-4 w-4" /></button></header>
      <div className="space-y-4 p-4 sm:p-5">
        <TagGroup title="Теги стрима" values={tags} options={options} onChange={(values) => {
          setTags(values)
          setReset((prev) => prev.filter((name) => values.includes(name) === initialTags.includes(name)))
        }} />
        <p className="text-sm text-[var(--text-muted)]">
          Добавленные теги сохранятся при импорте. Удалённые теги не появятся снова автоматически.
        </p>
        {overrides.length > 0 && (
          <fieldset className="space-y-2 rounded-lg border border-white/10 p-3 text-sm">
            <legend className="px-1">Вернуть автоматический выбор</legend>
            <p className="text-[var(--text-muted)]">После сохранения отмеченные теги будут зависеть от игр, названия и участников стрима.</p>
            {overrides.map(({ name, decision }) => (
              <label key={name} className="flex items-center gap-2">
                <input type="checkbox" checked={reset.includes(name)}
                  disabled={busy || tags.includes(name) !== initialTags.includes(name)}
                  onChange={(event) => setReset(event.target.checked
                    ? [...reset, name] : reset.filter((item) => item !== name))} />
                {name}
                <span className="text-[var(--text-muted)]">
                  {{ include: 'добавлен вручную', exclude: 'исключён', legacy: 'сохранён при переносе' }[decision]}
                </span>
              </label>
            ))}
          </fieldset>
        )}
      </div>
      <footer className="flex justify-end gap-2 border-t border-white/10 p-4 sm:p-5"><button type="button" disabled={busy} onClick={onClose} className="rounded-md border border-white/15 px-3 py-1.5 text-sm text-[var(--text)] hover:bg-white/5 disabled:opacity-40">Отмена</button><button type="button" disabled={busy || !tagsChanged} onClick={() => void save()} className="rounded-md bg-[var(--accent)] px-3 py-1.5 text-sm font-medium text-black hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40">{busy ? 'Сохранение…' : 'Сохранить'}</button></footer>
  </Modal>
}

export function StreamTagsEditModal({ streamId, streamTitle, onClose }: { streamId: number; streamTitle: string; onClose: () => void }) {
  const tagsQuery = useQuery({
    queryKey: ['streams', 'tags', streamId],
    queryFn: () => getStreamTags(streamId),
    refetchOnMount: 'always',
  })
  const optionsQuery = useQuery({ queryKey: ['meta', 'stream-tags'], queryFn: listStreamTagOptions, staleTime: 60 * 60_000 })

  if ((tagsQuery.isFetching && !tagsQuery.isFetchedAfterMount) || optionsQuery.isLoading) return <Modal onClose={onClose} className="w-full max-w-lg rounded-xl border border-white/10 bg-[var(--card-bg)] p-5 text-sm text-[var(--text-muted)]"><p>Загрузка тегов…</p></Modal>
  if (tagsQuery.isError || !tagsQuery.data) return <Modal onClose={onClose} className="w-full max-w-lg rounded-xl border border-white/10 bg-[var(--card-bg)] p-5 text-sm text-red-300"><p>Не удалось загрузить теги. <button type="button" onClick={onClose} className="underline">Закрыть</button></p></Modal>
  return <StreamTagsEditContent streamId={streamId} streamTitle={streamTitle} initial={tagsQuery.data} options={(optionsQuery.data ?? []).map((item) => item.name)} onClose={onClose} />
}
