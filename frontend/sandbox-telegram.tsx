import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { queryClient } from '@/app/queryClient'
import { readCsrfToken } from '@/lib/csrf'
import './sandbox-telegram.css'

type Post = {
  id: number; message_id: number; text: string; media: string | null; status: string; links: string[]
}
type Job = {
  id: number; post: number | null; stream: number; status: string
  attempts: number; error: string | null; check_at: string | null
}
type Channel = {
  posts: Post[]
  jobs: Job[]
  enabled: boolean
  delay: number
  log: { id: number; job: number; kind: string; status: string; time: string }[]
}

const endpoint = '/api/sandbox/telegram'
const admin = '/api/v1/admin/telegram/post-stream/'
const initial = '🔴 Начинаем эфир!\nhttps://twitch.tv/sandboxstreamer'
const labels: Record<string, string> = {
  observed: 'Исходный пост', edited: 'Обновлено ботом', skipped: 'Ручная правка',
  waiting: 'Ожидание VOD', pending_selection: 'Нужен выбор поста', resolved: 'Запись найдена',
  no_vod: 'Нет записи', queued: 'В очереди', applying: 'Применяется', failed: 'Ошибка',
  edit_failed: 'Ошибка правки', undone: 'Отменено', publish: 'Публикация', undo: 'Отмена',
  restore: 'Восстановление', applied: 'Применено', completed: 'Готово', deferred: 'Отложено',
}

async function readChannel(signal: AbortSignal): Promise<Channel | null> {
  const response = await fetch(endpoint, { signal })
  if ([401, 403].includes(response.status)) return null
  if (!response.ok) throw new Error()
  return response.json()
}

export function TelegramPanel({ actor, close }: { actor: number; close: () => void }) {
  const [editing, setEditing] = useState<Post | null>(null)
  const [text, setText] = useState(initial)
  const [video, setVideo] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const textarea = useRef<HTMLTextAreaElement>(null)
  const { data, isError, refetch } = useQuery({
    queryKey: ['sandbox-telegram', actor],
    queryFn: ({ signal }) => readChannel(signal),
    enabled: !!actor,
    staleTime: 0,
    refetchInterval: query => query.state.data && !pending ? 3000 : false,
  }, queryClient)

  useEffect(() => {
    function escape(event: KeyboardEvent) {
      if (event.key === 'Escape') close()
    }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [close])

  function compose(post: Post | null) {
    setEditing(post)
    setText(post?.text ?? initial)
    setVideo(!!post?.media)
    setError('')
    textarea.current?.focus()
    textarea.current?.scrollIntoView({ block: 'center' })
  }

  async function send(url: string, body: object) {
    if (pending) return
    setPending(true)
    setError('')
    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': readCsrfToken() ?? '' },
        body: JSON.stringify(body),
      })
      const result = await response.json()
      if (!response.ok) {
        setError(typeof result.detail === 'string' ? result.detail : 'Проверьте текст поста и права доступа.')
        return
      }
      if (url === endpoint) compose(null)
      await refetch()
      void queryClient.invalidateQueries({ predicate: query => query.queryKey[0] !== 'sandbox-telegram' })
    } catch {
      setError('Нет связи с API. Проверьте канал перед повтором.')
    } finally {
      setPending(false)
    }
  }

  function jobRow(job: Job) {
    const post = data?.posts.find(item => item.id === job.post)
    const waiting = ['waiting', 'pending_selection'].includes(job.status) && job.check_at
    const editable = post && post.status !== 'skipped' && !['applying', 'queued'].includes(job.status)
    return <article key={job.id}>
      <b>Эфир #{job.stream} · {labels[job.status] ?? job.status}</b>
      <small>Задача #{job.id} · {post ? 'Пост #' + post.message_id : job.post ? 'Анонс ID ' + job.post : 'Пост не выбран'} · Неудачных проверок — {job.attempts}</small>
      {waiting && data?.enabled && <small>Проверка в {new Date(waiting).toLocaleTimeString()}</small>}
      {post?.status === 'skipped' && <small>После ручного изменения бот больше не правит этот пост.</small>}
      {job.error && <small className="st-error">{job.error === 'VOD not found in channel archive' ? 'Запись ещё не появилась' : job.error}</small>}
      <div className="ss-row">
        {waiting && data?.enabled && <button onClick={() => send(endpoint + '/check/' + job.id, {})}>Проверить сейчас</button>}
        {editable && (job.status === 'edited'
          ? <button onClick={() => send(admin + 'undo', { run_id: job.id })}>Отменить правку</button>
          : <button onClick={() => send(admin + 'publish', { run_id: job.id })}>Применить шаблон</button>)}
      </div>
    </article>
  }

  return <section className="sc-panel ss-panel st-panel" aria-label="Виртуальный Telegram">
    <div className="sc-head">
      <strong>Telegram <span className="sc-live">Только локально</span></strong>
      <button onClick={close} aria-label="Закрыть Telegram">×</button>
    </div>
    {(error || isError) && <div role="alert">{error || 'Не удалось загрузить канал'}</div>}
    <div className="sc-log">
      {(!actor || data === null) && <p>Выберите редактора, администратора, стримера или владельца для работы с каналом.</p>}
      {actor > 0 && data && <fieldset disabled={pending}>
        <form onSubmit={event => {
          event.preventDefault()
          void send(endpoint, { text, media: video ? 'video' : 'text', message_id: editing?.message_id, previous: editing?.text })
        }}>
          <label>{editing ? 'Ручная правка поста #' + editing.message_id : 'Новый анонс'}
            <textarea ref={textarea} rows={3} required maxLength={video ? 1024 : 4096}
              value={text} onChange={event => setText(event.target.value)} />
          </label>
          <div className="ss-row">
            {editing ? <button type="button" onClick={() => compose(null)}>Отмена</button> :
              <select aria-label="Формат поста" value={video ? 'video' : 'text'} onChange={event => setVideo(event.target.value === 'video')}>
                <option value="text">Текст</option><option value="video">Подпись к видео</option>
              </select>}
            <button type="submit" disabled={!text.trim() || editing?.text === text.trim()}>{editing ? 'Сохранить' : 'Создать пост'}</button>
          </div>
        </form>
        <p>{editing?.status === 'edited'
          ? 'После ручной правки бот больше не сможет изменить этот пост.'
          : 'Создайте пост со ссылкой на канал, проведите эфир и создайте VOD в панели «Эфир».'}</p>
        <div className="ss-row">
          <small>{data.enabled ? 'Автопроверка через ' + data.delay + ' с' : 'Автопроверка выключена'}</small>
          <a href="/admin/telegram" onClick={close}>Настройки и выбор поста ↗</a>
        </div>
        {data.jobs.length > 0 && <>
          <h3>Очередь</h3>
          {jobRow(data.jobs[0])}
          {data.jobs.length > 1 && <details><summary>Предыдущие задачи</summary>{data.jobs.slice(1).map(jobRow)}</details>}
        </>}
        {data.log.length > 0 && <details>
          <summary>Журнал правок</summary>
          {data.log.map(item => <small key={item.id}>{new Date(item.time).toLocaleTimeString()} · #{item.job} · {labels[item.kind] ?? item.kind} · {labels[item.status] ?? item.status}</small>)}
        </details>}
        <h3>Посты канала</h3>
        {data.posts.map(post => <article key={post.id}>
          <small>#{post.message_id} · {post.media ? 'Видео' : 'Текст'} · {labels[post.status] ?? post.status}</small>
          <div className="st-text">{post.text}</div>
          {post.links.map((url, index) => url.startsWith(location.origin + '/api/sandbox/vod/') &&
            <a key={index} href={url} target="_blank" rel="noreferrer">Запись {index + 1} ↗ </a>)}
          <button onClick={() => compose(post)}>Изменить вручную</button>
        </article>)}
      </fieldset>}
    </div>
  </section>
}
