import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link2, X } from 'lucide-react'
import { toast } from 'sonner'

import { Modal } from '@/components/ui/Modal'
import { createManualRecording, listRecordingStreams } from './api'

export function AddRecordingModal({ onClose }: { onClose: () => void }) {
  const queryClient = useQueryClient()
  const streamsQuery = useQuery({
    queryKey: ['media', 'recording-streams'],
    queryFn: listRecordingStreams,
    staleTime: 5 * 60_000,
  })
  const [streamId, setStreamId] = useState('')
  const [url, setUrl] = useState('')
  const [busy, setBusy] = useState(false)

  const save = async () => {
    if (!streamId || !url.trim() || busy) return
    setBusy(true)
    try {
      await createManualRecording(Number(streamId), url.trim())
      await queryClient.invalidateQueries({ queryKey: ['media', 'recordings'] })
      toast.success('Запись добавлена.')
      onClose()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Не удалось добавить запись.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal onClose={onClose} busy={busy} labelledBy="add-recording-title" className="w-full max-w-xl overflow-hidden rounded-xl border border-white/10 bg-[var(--card-bg)] shadow-2xl">
        <header className="flex items-start justify-between gap-4 border-b border-white/10 p-4 sm:p-5">
          <div>
            <h2 id="add-recording-title" className="font-social text-sm uppercase">Добавить запись</h2>
            <p className="mt-1 text-sm text-[var(--text-muted)]">Выберите стрим и вставьте ссылку на запись.</p>
          </div>
          <button type="button" disabled={busy} onClick={onClose} className="rounded p-1.5 text-[var(--text-muted)] hover:text-[var(--text)] disabled:opacity-40" aria-label="Закрыть"><X className="h-5 w-5" /></button>
        </header>
        <div className="space-y-4 p-4 sm:p-5">
          {streamsQuery.isError ? <p className="text-sm text-red-300">Не удалось загрузить список стримов.</p> : null}
          <label className="block space-y-1.5">
            <span className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">Стрим</span>
            <select value={streamId} onChange={(event) => setStreamId(event.target.value)} disabled={busy || streamsQuery.isLoading} className="w-full rounded-md border border-white/15 bg-[var(--section-bg)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]">
              <option value="">Выберите стрим…</option>
              {(streamsQuery.data ?? []).map((stream) => <option key={stream.id} value={stream.id}>{new Date(stream.started_at).toLocaleString('ru-RU')} — {stream.title}</option>)}
            </select>
          </label>
          <label className="block space-y-1.5">
            <span className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">Ссылка</span>
            <input type="url" value={url} onChange={(event) => setUrl(event.target.value)} placeholder="Twitch, YouTube или Boosty" disabled={busy} className="w-full rounded-md border border-white/15 bg-[var(--section-bg)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]" />
          </label>
        </div>
        <footer className="flex justify-end gap-2 border-t border-white/10 p-4 sm:p-5">
          <button type="button" disabled={busy} onClick={onClose} className="rounded-md border border-white/15 px-3 py-1.5 text-sm text-[var(--text)] hover:bg-white/5 disabled:opacity-40">Отмена</button>
          <button type="button" disabled={busy || !streamId || !url.trim()} onClick={() => void save()} className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent)] px-3 py-1.5 text-sm font-medium text-black hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"><Link2 className="h-4 w-4" />{busy ? 'Добавление…' : 'Добавить запись'}</button>
        </footer>
    </Modal>
  )
}
