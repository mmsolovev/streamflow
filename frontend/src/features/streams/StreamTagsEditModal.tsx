import { useState } from 'react'
import { toast } from 'sonner'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { X } from 'lucide-react'

import { Modal } from '@/components/ui/Modal'
import { TagGroup, GameTagsEditButton } from '@/features/games/GameTagsEditModal'
import { getStreamTags, listStreamTagOptions, updateStreamTags } from '@/features/streams/api'

export { GameTagsEditButton as StreamTagsEditButton }

function StreamTagsEditContent({ streamId, streamTitle, initialTags, options, onClose }: { streamId: number; streamTitle: string; initialTags: string[]; options: string[]; onClose: () => void }) {
  const queryClient = useQueryClient()
  const [tags, setTags] = useState(initialTags)
  const [busy, setBusy] = useState(false)
  const tagsChanged = tags.length !== initialTags.length
    || tags.some((tag) => !initialTags.some((initial) => initial.toLowerCase() === tag.toLowerCase()))

  const save = async () => {
    setBusy(true)
    try {
      await updateStreamTags(streamId, tags)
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
      <div className="p-4 sm:p-5"><TagGroup title="Теги стрима" values={tags} options={options} onChange={setTags} /></div>
      <footer className="flex justify-end gap-2 border-t border-white/10 p-4 sm:p-5"><button type="button" disabled={busy} onClick={onClose} className="rounded-md border border-white/15 px-3 py-1.5 text-sm text-[var(--text)] hover:bg-white/5 disabled:opacity-40">Отмена</button><button type="button" disabled={busy || !tagsChanged} onClick={() => void save()} className="rounded-md bg-[var(--accent)] px-3 py-1.5 text-sm font-medium text-black hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40">{busy ? 'Сохранение…' : 'Сохранить'}</button></footer>
  </Modal>
}

export function StreamTagsEditModal({ streamId, streamTitle, onClose }: { streamId: number; streamTitle: string; onClose: () => void }) {
  const tagsQuery = useQuery({ queryKey: ['streams', 'tags', streamId], queryFn: () => getStreamTags(streamId) })
  const optionsQuery = useQuery({ queryKey: ['meta', 'stream-tags'], queryFn: listStreamTagOptions, staleTime: 60 * 60_000 })

  if (tagsQuery.isLoading || optionsQuery.isLoading) return <Modal onClose={onClose} className="w-full max-w-lg rounded-xl border border-white/10 bg-[var(--card-bg)] p-5 text-sm text-[var(--text-muted)]"><p>Загрузка тегов…</p></Modal>
  if (tagsQuery.isError || !tagsQuery.data) return <Modal onClose={onClose} className="w-full max-w-lg rounded-xl border border-white/10 bg-[var(--card-bg)] p-5 text-sm text-red-300"><p>Не удалось загрузить теги. <button type="button" onClick={onClose} className="underline">Закрыть</button></p></Modal>
  return <StreamTagsEditContent streamId={streamId} streamTitle={streamTitle} initialTags={tagsQuery.data.tags} options={(optionsQuery.data ?? []).map((item) => item.name)} onClose={onClose} />
}
