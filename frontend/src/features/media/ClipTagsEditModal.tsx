import { useState } from 'react'
import { toast } from 'sonner'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { X } from 'lucide-react'

import { Modal } from '@/components/ui/Modal'
import { TagGroup } from '@/features/games/GameTagsEditModal'
import { getClipTags, listClipTagOptions, updateClipTags } from './api'

function ClipTagsEditContent({
  clipId,
  clipTitle,
  initialTags,
  options,
  onClose,
}: {
  clipId: number
  clipTitle: string
  initialTags: string[]
  options: string[]
  onClose: () => void
}) {
  const queryClient = useQueryClient()
  const [draftTags, setDraftTags] = useState<string[]>(() => [...initialTags])
  const [busy, setBusy] = useState(false)
  const tagsChanged = draftTags.length !== initialTags.length
    || draftTags.some((tag) => !initialTags.some((initial) => initial.toLowerCase() === tag.toLowerCase()))

  const save = async () => {
    const tagsToSave = [...draftTags]
    setBusy(true)
    try {
      const saved = await updateClipTags(clipId, tagsToSave)
      if (saved.tags.length !== tagsToSave.length || saved.tags.some((tag, index) => tag !== tagsToSave[index])) {
        throw new Error('Сервер вернул другой набор тегов.')
      }
      await queryClient.invalidateQueries({ queryKey: ['media', 'clips'] })
      await queryClient.invalidateQueries({ queryKey: ['media', 'clip-tag-options'] })
      toast.success('Теги клипа сохранены.')
      onClose()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Не удалось сохранить теги.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal onClose={onClose} busy={busy} labelledBy="clip-tags-edit-title" className="max-h-[94vh] w-full max-w-2xl overflow-y-auto rounded-xl border border-white/10 bg-[var(--card-bg)] shadow-2xl">
        <header className="flex items-start justify-between gap-4 border-b border-white/10 p-4 sm:p-5">
          <div>
            <h2 id="clip-tags-edit-title" className="font-social text-sm uppercase">Редактирование тегов клипа</h2>
            <p className="mt-1 truncate text-sm text-[var(--text-muted)]" title={clipTitle}>{clipTitle}</p>
          </div>
          <button type="button" disabled={busy} onClick={onClose} className="rounded p-1.5 text-[var(--text-muted)] hover:text-[var(--text)] disabled:opacity-40" aria-label="Закрыть"><X className="h-4 w-4" /></button>
        </header>
        <div className="p-4 sm:p-5">
          <TagGroup title="Теги клипа" values={draftTags} options={options} onChange={(next) => setDraftTags([...next])} />
        </div>
        <footer className="flex justify-end gap-2 border-t border-white/10 p-4 sm:p-5">
          <button type="button" disabled={busy} onClick={onClose} className="rounded-md border border-white/15 px-3 py-1.5 text-sm text-[var(--text)] hover:bg-white/5 disabled:opacity-40">Отмена</button>
          <button type="button" disabled={busy || !tagsChanged} onClick={() => void save()} className="rounded-md bg-[var(--accent)] px-3 py-1.5 text-sm font-medium text-black hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40">{busy ? 'Сохранение…' : 'Сохранить'}</button>
        </footer>
    </Modal>
  )
}

export function ClipTagsEditModal({
  clipId,
  clipTitle,
  onClose,
}: {
  clipId: number
  clipTitle: string
  onClose: () => void
}) {
  const tagsQuery = useQuery({
    queryKey: ['media', 'clip-tags', clipId],
    queryFn: () => getClipTags(clipId),
  })
  const optionsQuery = useQuery({
    queryKey: ['media', 'clip-tag-options'],
    queryFn: listClipTagOptions,
    staleTime: 60 * 60_000,
  })

  if (tagsQuery.isLoading || optionsQuery.isLoading) {
    return <Modal onClose={onClose} className="w-full max-w-lg rounded-xl border border-white/10 bg-[var(--card-bg)] p-5 text-sm text-[var(--text-muted)]"><p>Загрузка тегов…</p></Modal>
  }
  if (tagsQuery.isError || !tagsQuery.data || optionsQuery.isError) {
    return <Modal onClose={onClose} className="w-full max-w-lg rounded-xl border border-white/10 bg-[var(--card-bg)] p-5 text-sm text-red-300"><p>Не удалось загрузить теги. <button type="button" onClick={onClose} className="underline">Закрыть</button></p></Modal>
  }

  const options = (optionsQuery.data ?? []).map((item) => item.label.replace(/^Тег:\s*/i, ''))
  return <ClipTagsEditContent key={clipId} clipId={clipId} clipTitle={clipTitle} initialTags={tagsQuery.data.tags} options={options} onClose={onClose} />
}
