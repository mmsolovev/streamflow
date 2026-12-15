import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link2, Trash2, X } from 'lucide-react'
import { toast } from 'sonner'

import type { RecordingView } from '@/api/types'
import { Modal } from '@/components/ui/Modal'
import { deleteManualRecording, listRecordingStreams, updateManualRecording } from './api'

export function ManualRecordingEditModal({ recording, onClose }: { recording: RecordingView; onClose: () => void }) {
  const queryClient = useQueryClient()
  const streamsQuery = useQuery({ queryKey: ['media', 'recording-streams'], queryFn: listRecordingStreams, staleTime: 5 * 60_000 })
  const [streamId, setStreamId] = useState(String(recording.stream_id))
  const [url, setUrl] = useState(recording.url)
  const [busy, setBusy] = useState(false)

  const run = async (action: () => Promise<unknown>, message: string) => {
    if (busy) return
    setBusy(true)
    try {
      await action()
      await queryClient.invalidateQueries({ queryKey: ['media', 'recordings'] })
      toast.success(message)
      onClose()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Не удалось изменить запись.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal onClose={onClose} busy={busy} labelledBy="edit-recording-title" className="w-full max-w-xl overflow-hidden rounded-xl border border-white/10 bg-[var(--card-bg)] shadow-2xl">
        <header className="flex items-start justify-between gap-4 border-b border-white/10 p-4 sm:p-5"><div><h2 id="edit-recording-title" className="font-social text-sm uppercase">Редактирование записи</h2><p className="mt-1 truncate text-sm text-[var(--text-muted)]">{recording.title}</p></div><button type="button" disabled={busy} onClick={onClose} className="rounded p-1.5 text-[var(--text-muted)] hover:text-[var(--text)] disabled:opacity-40" aria-label="Закрыть"><X className="h-5 w-5" /></button></header>
        <div className="space-y-4 p-4 sm:p-5">
          <label className="block space-y-1.5"><span className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">Стрим</span><select value={streamId} onChange={(event) => setStreamId(event.target.value)} disabled={busy || streamsQuery.isLoading} className="w-full rounded-md border border-white/15 bg-[var(--section-bg)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]">{(streamsQuery.data ?? []).map((stream) => <option key={stream.id} value={stream.id}>{new Date(stream.started_at).toLocaleString('ru-RU')} — {stream.title}</option>)}</select></label>
          <label className="block space-y-1.5"><span className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">Ссылка</span><input type="url" value={url} onChange={(event) => setUrl(event.target.value)} disabled={busy} className="w-full rounded-md border border-white/15 bg-[var(--section-bg)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]" /></label>
        </div>
        <footer className="flex flex-wrap justify-between gap-2 border-t border-white/10 p-4 sm:p-5"><button type="button" disabled={busy} onClick={() => void run(() => deleteManualRecording(recording.id), 'Запись удалена.')} className="inline-flex items-center gap-1.5 rounded-md border border-red-400/20 px-3 py-1.5 text-sm text-red-300 hover:bg-red-400/10 disabled:opacity-40"><Trash2 className="h-4 w-4" />Удалить</button><div className="flex gap-2"><button type="button" disabled={busy} onClick={onClose} className="rounded-md border border-white/15 px-3 py-1.5 text-sm text-[var(--text)] hover:bg-white/5 disabled:opacity-40">Отмена</button><button type="button" disabled={busy || !streamId || !url.trim()} onClick={() => void run(() => updateManualRecording(recording.id, Number(streamId), url.trim()), 'Запись обновлена.')} className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent)] px-3 py-1.5 text-sm font-medium text-black hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"><Link2 className="h-4 w-4" />Сохранить</button></div></footer>
    </Modal>
  )
}
