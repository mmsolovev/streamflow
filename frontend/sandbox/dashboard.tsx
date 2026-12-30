import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  ArrowUpRight, ChevronRight, Database, FlaskConical, MessageCircle, Pause, Play,
  Radio, RefreshCw, Search, Send, Server, ShieldCheck, Table2, Unplug,
} from 'lucide-react'
import { queryClient } from '@/app/queryClient'
import { readCsrfToken } from '@/lib/csrf'
import '@/index.css'
import '@/styles/fonts'
import './dashboard.css'

const endpoint = '/api/sandbox/dashboard'
const channels = { chat: 'Чат', stream: 'Эфир', telegram: 'Telegram', sources: 'API', scenario: 'Сценарии' }
const jobNames: Record<string, string> = {
  edited: 'Анонс обновлён', waiting: 'Ожидание VOD', queued: 'В очереди', applying: 'Обработка',
  pending_selection: 'Выберите пост', resolved: 'VOD найден', undone: 'Правка отменена',
  no_vod: 'Нет VOD', failed: 'Ошибка', edit_failed: 'Ошибка правки',
}
const actions: Record<string, string> = {
  publish: 'Публикация', undo: 'Отмена', restore: 'Восстановление', applied: 'готово',
  completed: 'готово', undone: 'отменено', queued: 'в очереди', failed: 'ошибка',
  ok: 'успех', pending: 'ожидание', cancelled: 'отмена', timeout: 'таймаут',
}
function description(item: LogItem) {
  if (item.source !== 'telegram' && item.source !== 'sources') return item.text
  return item.text.split(' · ').map(part => actions[part] ?? part).join(' · ')
}
type Panel = Exclude<keyof typeof channels, 'scenario'>
type LogItem = { source: keyof typeof channels; time: string; text: string; error: boolean }
type Snapshot = {
  profile: string; postgres: string; uptime: number; actor: number; admin: boolean; editor: boolean
  running: string | null
  stream: { live: boolean; stream_id: string | null; stream_db_id?: number; title?: string; category?: string; viewers?: number; samples?: number; vod?: number }
  chat: { enabled: boolean; pending: number; messages: number }
  job: { id: number; status: string; error: string | null } | null
  sources: null | {
    running: string | null; rows: number; games: { id: number; title: string }[]
    rules: Record<string, { mode: string; once: boolean; delay_ms: number }>
  }
  events: LogItem[]
}

function Journal({ data }: { data: Snapshot }) {
  const [filter, setFilter] = useState('')
  const [search, setSearch] = useState('')
  const [paused, setPaused] = useState<LogItem[] | null>(null)
  const [errors, setErrors] = useState(false)
  const list = (paused ?? data.events).filter(item =>
    (!filter || item.source === filter) && (!errors || item.error)
    && description(item).toLowerCase().includes(search.trim().toLowerCase()))
  return <section className="sd-box sd-log">
    <div className="sd-between">
      <h2>Журнал событий <small>{list.length}</small></h2>
      <button onClick={() => setPaused(paused ? null : data.events)}>
        {paused ? <Play /> : <Pause />}{paused ? 'Продолжить' : 'Пауза'}
      </button>
    </div>
    <div className="sd-filters">
      <label><Search /><input type="search" aria-label="Поиск в журнале" placeholder="Поиск" value={search} onChange={e => setSearch(e.target.value)} /></label>
      <select value={filter} aria-label="Источник событий" onChange={e => setFilter(e.target.value)}>
        <option value="">Все события</option>
        {Object.entries(channels).filter(([key]) => key === 'telegram' ? data.editor :
          key === 'scenario' || key === 'sources' ? data.admin : true)
          .map(([key, label]) => <option value={key} key={key}>{label}</option>)}
      </select>
      <button aria-pressed={errors} onClick={() => setErrors(!errors)}>Ошибки</button>
    </div>
    <div className="sd-lines" tabIndex={0} aria-label="Список событий">
      {!list.length && <p>{data.events.length ? 'Нет подходящих событий.' : 'Здесь появятся сообщения чата, события эфира и результаты проверок.'}</p>}
      {list.map((item, i) => <div key={item.time + item.source + i} className={item.error ? 'sd-error' : ''}>
        <time title={new Date(item.time).toLocaleString('ru')}>{new Date(item.time).toLocaleTimeString('ru')}</time>
        <b data-source={item.source}>{channels[item.source]}</b>
        <span>{description(item)}</span>
      </div>)}
    </div>
  </section>
}

export function Dashboard({ open }: { open: (name: Panel) => void }) {
  const [pending, setPending] = useState('')
  const [result, setResult] = useState({ message: '', error: false })
  const { data, isError, refetch, isFetching } = useQuery({
    queryKey: ['sandbox-dashboard'],
    queryFn: async ({ signal }): Promise<Snapshot> => {
      const response = await fetch(endpoint, { signal })
      if (!response.ok) throw new Error()
      return response.json()
    },
    refetchInterval: 3000, retry: false,
  }, queryClient)
  async function run(action: string) {
    if (pending || !data) return
    setPending(action)
    setResult({ message: '', error: false })
    const chat = action === 'chat'
    try {
      const response = await fetch(chat ? '/api/sandbox/chat' : endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': readCsrfToken() ?? '' },
        body: JSON.stringify(chat ? { text: '!help' } : { action, stream_id: data.stream.stream_id }),
      })
      const body = await response.json()
      const detail = body.detail?.message ?? body.detail
      setResult({
        message: response.ok ? body.message ?? 'Команда !help отправлена. Ответ появится в журнале.' :
          typeof detail === 'string' ? detail : 'Проверьте роль и состояние стенда.',
        error: !response.ok,
      })
    } catch {
      setResult({ message: 'Связь прервалась. Проверьте журнал перед повтором.', error: true })
    } finally {
      await refetch()
      setPending('')
    }
  }

  if (!data) return <main className="sd"><h1>Sandbox</h1>
    <p>{isError ? 'Нет связи с API. Повторяем подключение…' : 'Подключение к стенду…'}</p></main>
  const { stream, chat, job, sources } = data
  const busy = !!(isError || pending || data.running)
  const rules = Object.entries(sources?.rules ?? {}).filter(([, rule]) => rule.mode !== 'ok' || rule.delay_ms || rule.once)
  const cards = [
    { name: 'chat', Icon: MessageCircle, title: chat.enabled ? 'Бот включён' : 'Бот выключен',
      meta: chat.pending ? 'В обработке · ' + chat.pending : 'Сообщений · ' + chat.messages },
    { name: 'stream', Icon: Radio, title: stream.live ? 'В эфире · ' + stream.viewers : 'Офлайн',
      meta: stream.category ?? 'Эфиров ещё нет' },
    { name: 'telegram', Icon: Send, title: !data.editor ? 'Нет доступа' : job ? jobNames[job.status] ?? job.status : 'Нет задач',
      meta: job ? 'Задача #' + job.id : 'Виртуальный канал' },
    { name: 'sources', Icon: Unplug, title: !sources ? 'Нет доступа' : sources.running ? 'Обработка' : rules.length ? 'Изменено · ' + rules.length : 'Все доступны',
      meta: sources ? 'Sheets · ' + sources.rows + ' строк' : 'Внешние сервисы' },
  ] as const
  return <main className="sd">
    <div className="sd-between sd-title">
      <div><div className="sd-overline"><FlaskConical />Sandbox / {data.profile}</div><h1>Управление стендом</h1></div>
      <button onClick={() => void refetch()} disabled={isFetching}><RefreshCw />Обновить</button>
    </div>
    <div className="sd-env">
      <span className={isError ? 'sd-error' : ''}><Server />{isError ? 'Нет связи с API' : 'API работает · ' + (data.uptime < 60 ? data.uptime + ' с' : Math.floor(data.uptime / 60) + ' мин')}</span>
      <span><Database />PostgreSQL {data.postgres}</span>
      <span><ShieldCheck />Локальный режим</span>
      <a href="/tabula/games">Открыть сайт <ArrowUpRight /></a>
    </div>
    {isError && <p role="alert">Отображается последний снимок. Подключаемся повторно…</p>}
    <div className="sd-cards">
      {cards.map(({ name, Icon, title, meta }) => <button key={name} onClick={() => open(name)} data-source={name}>
        <span><Icon />{channels[name]}<ChevronRight /></span><strong>{title}</strong><small>{meta}</small>
      </button>)}
    </div>
    <div className="sd-grid">
      <div className="sd-stack">
        <section className="sd-box">
          <h2>Сценарии</h2>
          <div className="sd-task">
            <div><h3>Лото</h3><p>Выберите стримера или владельца. Разыграйте приз и проверьте покупку, кражу и возврат баллов в блоке «Виртуальный Twitch · VIP».</p></div>
            <a href="/tabula/lotto">Открыть лото <ArrowUpRight /></a>
          </div>
          {!data.admin && <p>Для запуска всех сценариев выберите администратора, стримера или владельца в верхней полосе.</p>}
          <div className="sd-task">
            <div><h3>Ответ бота</h3><p>Отправить !help в локальный чат.</p></div>
            <button disabled={busy || !data.actor || !chat.enabled} onClick={() => run('chat')}><Play />Чат</button>
          </div>
          <div className="sd-task">
            <div><h3>От анонса до VOD</h3><p>Создать эфир на 10 минут, завершить его и добавить запись в новый пост.</p></div>
            <button disabled={busy || !data.admin || !data.editor || stream.live} onClick={() => run('broadcast')}><Play />Эфир</button>
          </div>
          <div className="sd-task">
            <div><h3>Каталог и Sheets</h3><p>Импортировать три игры и выгрузить локальную таблицу.</p></div>
            <button disabled={busy || !data.admin || !!sources?.running} onClick={() => run('catalog')}><Table2 />Импорт</button>
          </div>
          {pending || data.running ? <p role="status">Сценарий выполняется…</p> : result.message &&
            <p role={result.error ? 'alert' : 'status'}>{result.message}</p>}
        </section>
        <section className="sd-box sd-detail">
          <h2>Данные профиля · {data.profile}</h2>
          <p>{stream.title ? 'Эфир #' + stream.stream_db_id + ' · ' + stream.title + ' · замеров ' + stream.samples : 'Пока нет тестового эфира.'}</p>
          {stream.live && <button onClick={() => open('stream')}>Перейти к эфиру</button>}
          {stream.vod && <a href={'/tabula/recordings?filters=recording%3A' + stream.vod}>Открыть VOD <ArrowUpRight /></a>}
          {job?.error && <p className="sd-error">{job.error}</p>}
          {rules.map(([key, rule]) => <p key={key}>{key.toUpperCase()} · {rule.mode} · {rule.delay_ms} мс {rule.once && '· 1 раз'}</p>)}
          {sources?.games.map(game => <a key={game.id} href={'/tabula/games/' + game.id}>{game.title}<ArrowUpRight /></a>)}
        </section>
      </div>
      <Journal key={data.actor} data={data} />
    </div>
  </main>
}
