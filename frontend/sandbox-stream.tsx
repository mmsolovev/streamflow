import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { queryClient } from '@/app/queryClient'
import { readCsrfToken } from '@/lib/csrf'
import './sandbox-stream.css'

type Broadcast = {
  stream_id: string | null
  live: boolean
  title: string
  category: string
  started_at: string
  ended_at: string | null
  samples: number
  viewers: number
  peak: number
  followers: number
  segments: string[]
  vod: number | null
  log: { time: string; event: string; text: string }[]
}

const endpoint = '/api/sandbox/stream'
const key = ['sandbox-stream']
async function get<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(path, { signal })
  if (!response.ok) throw new Error('Ошибка загрузки')
  return response.json()
}

export function StreamPanel({ actor, close }: { actor: number; close: () => void }) {
  const [pending, setPending] = useState('')
  const [error, setError] = useState('')
  const { data, isError, dataUpdatedAt } = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => get<Broadcast>(endpoint, signal),
    refetchInterval: pending ? false : 4000,
  }, queryClient)
  const me = useQuery({
    queryKey: ['sandbox-permissions', actor],
    enabled: !!actor,
    queryFn: ({ signal }) => get<{ capabilities: string[]; can_write: boolean }>('/api/v1/auth/me', signal),
  }, queryClient)
  const write = !!actor && me.data?.can_write
  const manage = write && me.data?.capabilities.includes('admin_commands')
  useEffect(() => {
    function escape(event: KeyboardEvent) {
      if (event.key === 'Escape') close()
    }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [close])

  async function emit(action: string, values = {}) {
    if (!data || pending) return
    setPending(action)
    setError('')
    try {
      const response = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': readCsrfToken() ?? '' },
        body: JSON.stringify({ action, stream_id: data.stream_id, ...values }),
      })
      const result = await response.json()
      if (!response.ok) {
        setError(typeof result.detail === 'string' ? result.detail : 'Проверьте поля и права пользователя.')
        return
      }
      await queryClient.cancelQueries({ queryKey: key })
      queryClient.setQueryData(key, result)
      void queryClient.invalidateQueries()
    } catch {
      setError('API недоступен. Проверьте состояние эфира перед повтором.')
    } finally {
      setPending('')
    }
  }

  const minutes = data?.stream_id
    ? Math.floor(((data.ended_at ? Date.parse(data.ended_at) : dataUpdatedAt) - Date.parse(data.started_at)) / 60000)
    : 0
  return <section className="sc-panel ss-panel" aria-label="Симулятор эфира">
    <div className="sc-head">
      <strong>Эфир <span className={data?.live ? 'sc-live' : 'sc-warn'}>
        {data?.live ? '● В эфире' : 'Офлайн'}
      </span></strong>
      <button onClick={close} aria-label="Закрыть эфир">×</button>
    </div>
    {(error || isError) && <div role="alert">{error || 'Нет связи с API'}</div>}
    {pending && <div role="status">{pending === 'raid' ? 'Обработка рейда…' : 'Сохранение…'}</div>}
    {data && <div className="sc-log">
      {data.stream_id && <>
        <b>{data.title}</b> · {minutes} мин
        <p>{data.segments.join(' → ')}</p>
        <div className="ss-stats">
          <span>{data.viewers}<small>Зрители</small></span>
          <span>{data.peak}<small>Пик</small></span>
          <span>{data.followers}<small>Фолловеры</small></span>
          <span>{data.samples}<small>Замеры</small></span>
        </div>
      </>}
      <fieldset disabled={!!pending}>
        {data.vod && <a href={'/media/recordings?filters=recording%3A' + data.vod} onClick={close}>Открыть запись в «Медиа» ↗</a>}
        {!data.live && data.stream_id && !data.vod && manage &&
          <button onClick={() => emit('vod')}>Создать VOD без видео</button>}
        {manage ? <>
          <form key={JSON.stringify([data.stream_id, data.title, data.category, data.viewers])} onSubmit={event => {
            event.preventDefault()
            const fields = new FormData(event.currentTarget)
            void emit(data.live ? 'update' : 'online', {
              title: fields.get('title'), category: fields.get('category'), viewers: Number(fields.get('viewers')),
            })
          }}>
            <label>Название<input name="title" required maxLength={140} defaultValue={data.title ?? 'Вечерний эфир'} /></label>
            <div className="ss-row">
              <label>Категория<input name="category" required maxLength={100} list="ss-games" defaultValue={data.category ?? 'Тихая гавань · 1'} /></label>
              <datalist id="ss-games"><option>Тихая гавань · 1</option><option>Лунный экспресс · 2</option></datalist>
              <label>Зрители<input name="viewers" type="number" min={0} max={1000000} required defaultValue={data.viewers ?? 35} /></label>
            </div>
            <div className="ss-row">
              <button type="submit">{data.live ? 'Применить' : 'Начать эфир'}</button>
              {data.live && <>
                <button type="button" onClick={() => emit('advance')}>+10 минут</button>
                <button type="button" className="ss-end" onClick={() => emit('offline')}>Завершить</button>
              </>}
            </div>
          </form>
          {data.live && <small>Добавьте по 10 минут на игру для статистики.</small>}
        </> : <p>Управлять эфиром могут владелец, стример и администратор.</p>}
        {data.live && write && <>
          <h3>События зрителя</h3>
          <div className="ss-row">
            <button onClick={() => emit('follow')}>Фоллоу</button>
            <button onClick={() => emit('subscribe')}>Подписка</button>
          </div>
          <form className="ss-row" onSubmit={event => {
            event.preventDefault()
            void emit('reward', { reward: new FormData(event.currentTarget).get('reward') })
          }}>
            <input name="reward" aria-label="Название награды" required maxLength={45} defaultValue="Выбрать следующую игру" />
            <button type="submit">Награда</button>
          </form>
        </>}
        {data.live && manage && <>
          <h3>Входящий рейд</h3>
          <form className="ss-row" onSubmit={event => {
            event.preventDefault()
            const fields = new FormData(event.currentTarget)
            void emit('raid', { raider: fields.get('raider'), viewers: Number(fields.get('count')) })
          }}>
            <input name="raider" aria-label="Канал рейда" required pattern="[a-zA-Z0-9_]{1,25}" defaultValue="sandboxraid" />
            <input name="count" aria-label="Участники рейда" type="number" required min={1} max={1000000} defaultValue={50} />
            <button type="submit">Рейд</button>
          </form>
          <small>От 50 зрителей благодарность может занять 10 секунд.</small>
        </>}
      </fieldset>
      <h3>Журнал событий</h3>
      {!data.log.length && <small>Пока нет событий в этом запуске API.</small>}
      {data.log.map(item => <div className="sc-line" key={item.time + item.event}>
        <time>{new Date(item.time).toLocaleTimeString()}</time><b>{item.event}</b>{item.text}
      </div>)}
    </div>}
  </section>
}
