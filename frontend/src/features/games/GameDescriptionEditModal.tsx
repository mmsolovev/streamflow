import { useState } from 'react'
import { Pencil, X } from 'lucide-react'
import { toast } from 'sonner'
import { useQuery, useQueryClient } from '@tanstack/react-query'

import { getGameDescription, updateGameDescription } from '@/features/games/api'
import { Modal } from '@/components/ui/Modal'

export function GameDescriptionEditButton({ onClick, gameName }: { onClick: () => void; gameName: string }) {
  return <button type="button" onClick={onClick} title={`Редактировать описание: ${gameName}`} aria-label={`Редактировать описание: ${gameName}`} className="shrink-0 rounded p-1 text-[var(--text-muted)] hover:text-[var(--accent)]"><Pencil className="h-3.5 w-3.5" /></button>
}

function Content({ gameId, gameName, initialRu, initialShort, onClose }: { gameId: number; gameName: string; initialRu: string | null; initialShort: string | null; onClose: () => void }) {
  const queryClient = useQueryClient()
  const [ru, setRu] = useState(initialRu ?? '')
  const [short, setShort] = useState(initialShort ?? '')
  const [busy, setBusy] = useState(false)
  const save = async () => {
    if (short.length > 200) { toast.error('Краткое описание должно быть не длиннее 200 символов.'); return }
    setBusy(true)
    try {
      await updateGameDescription(gameId, { description_ru: ru.trim() || null, description_short: short.trim() || null })
      void queryClient.invalidateQueries({ queryKey: ['games'] }); void queryClient.invalidateQueries({ queryKey: ['releases'] }); void queryClient.invalidateQueries({ queryKey: ['recommendations'] })
      toast.success('Описание сохранено.'); onClose()
    } catch (error) { toast.error(error instanceof Error ? error.message : 'Не удалось сохранить описание.') } finally { setBusy(false) }
  }
  return <Modal onClose={onClose} busy={busy} labelledBy="game-description-edit-title" className="w-full max-w-2xl overflow-hidden rounded-xl border border-white/10 bg-[var(--card-bg)] shadow-2xl">
      <header className="flex items-start justify-between gap-4 border-b border-white/10 p-4 sm:p-5"><div><h2 id="game-description-edit-title" className="font-social text-sm uppercase">Редактирование описания</h2><p className="mt-1 text-sm text-[var(--text-muted)]">{gameName}</p></div><button type="button" disabled={busy} onClick={onClose} className="rounded p-1.5 text-[var(--text-muted)] hover:text-[var(--text)]"><X className="h-4 w-4" /></button></header>
      <div className="space-y-4 p-4 sm:p-5"><label className="block space-y-1 text-sm"><span>Полное описание на русском</span><textarea value={ru} onChange={(event) => setRu(event.target.value)} rows={7} className="w-full rounded-md border border-white/15 bg-[var(--section-bg)] p-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]" /></label><label className="block space-y-1 text-sm"><span>Краткое описание <span className="text-[var(--text-muted)]">({short.length}/200)</span></span><textarea value={short} onChange={(event) => setShort(event.target.value)} maxLength={200} rows={3} className="w-full rounded-md border border-white/15 bg-[var(--section-bg)] p-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]" /></label></div>
      <footer className="flex justify-end gap-2 border-t border-white/10 p-4 sm:p-5"><button type="button" disabled={busy} onClick={onClose} className="rounded-md border border-white/15 px-3 py-1.5 text-sm">Отмена</button><button type="button" disabled={busy} onClick={() => void save()} className="rounded-md bg-[var(--accent)] px-3 py-1.5 text-sm font-medium text-black">{busy ? 'Сохранение…' : 'Сохранить'}</button></footer>
  </Modal>
}

export function GameDescriptionEditModal({ gameId, gameName, onClose }: { gameId: number; gameName: string; onClose: () => void }) {
  const query = useQuery({ queryKey: ['games', 'description', gameId], queryFn: () => getGameDescription(gameId) })
  if (query.isLoading) return <div className="fixed inset-0 z-[95] flex items-center justify-center bg-black/70 p-3"><section className="rounded-xl bg-[var(--card-bg)] p-5 text-sm">Загрузка описания…</section></div>
  if (query.isError || !query.data) return <div className="fixed inset-0 z-[95] flex items-center justify-center bg-black/70 p-3"><section className="rounded-xl bg-[var(--card-bg)] p-5 text-sm text-red-300">Не удалось загрузить описание. <button type="button" onClick={onClose} className="underline">Закрыть</button></section></div>
  return <Content gameId={gameId} gameName={gameName} initialRu={query.data.description_ru} initialShort={query.data.description_short} onClose={onClose} />
}
