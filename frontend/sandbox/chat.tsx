import { UserName } from '@/components/entity/UserName'
import { useEffect, useRef, useState } from 'react'
import { queryClient } from '@/app/queryClient'
import { readCsrfToken } from '@/lib/csrf'
import './chat.css'

type Line = {
  id: string
  kind: 'user' | 'bot' | 'system'
  name: string
  text: string
  time: string
  reply_to: string | null
}
type Command = { name: string; aliases: string[]; description: string }
type Feed = { items: Line[]; pending: number; enabled: boolean }
const path = '/api/sandbox/chat'
const examples = ['!лото', '!игра Тихая гавань · 1', '!рек Лесная станция', '!таймер 1м Проверка', '!help']
const clock = new Intl.DateTimeFormat('ru', { hour: '2-digit', minute: '2-digit' })

export function Chat({ actor, close }: { actor: number; close: () => void }) {
  const [lines, setLines] = useState<Line[]>([])
  const [commands, setCommands] = useState<Command[]>([])
  const [reply, setReply] = useState<Line | null>(null)
  const [draft, setDraft] = useState('')
  const [enabled, setEnabled] = useState(true)
  const [sending, setSending] = useState(false)
  const [pending, setPending] = useState(0)
  const [error, setError] = useState('')
  const [offline, setOffline] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const log = useRef<HTMLDivElement>(null)
  const follow = useRef(true)

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    let timer: number
    let cursor = ''
    async function refresh() {
      if (signal.aborted) return
      try {
        if (document.hidden) return
        const result = await fetch(path + (cursor ? '?after=' + cursor : ''), { signal })
        if (!result.ok) throw new Error()
        const feed = await result.json() as Feed
        if (feed.items.length) {
          cursor = feed.items[feed.items.length - 1].id
          setLines(prev => [...prev, ...feed.items].slice(-200))
        }
        setOffline(false)
        setPending(feed.pending)
        setEnabled(feed.enabled)
      } catch {
        if (!signal.aborted) setOffline(true)
      } finally {
        if (!signal.aborted) timer = window.setTimeout(refresh, document.hidden ? 2500 : 750)
      }
    }
    void fetch(path + '/commands', { signal }).then(r => r.json()).then(setCommands)
      .catch(() => { if (!signal.aborted) setError('Не удалось загрузить список команд') })
    void refresh()
    function escape(e: KeyboardEvent) { if (e.key === 'Escape') close() }
    document.addEventListener('keydown', escape)
    return () => {
      controller.abort()
      clearTimeout(timer)
      document.removeEventListener('keydown', escape)
    }
  }, [close])

  useEffect(() => {
    if (follow.current && log.current) log.current.scrollTop = log.current.scrollHeight
  }, [lines])

  function compose(text: string) {
    setDraft(text)
    input.current?.focus()
  }

  async function submit() {
    const text = draft.trim()
    if (!actor || !text || sending) return
    setSending(true)
    setError('')
    follow.current = true
    try {
      const response = await fetch(path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': readCsrfToken() ?? '' },
        body: JSON.stringify({ text, reply_to: reply?.id }),
      })
      if (!response.ok) {
        const data = await response.json().catch(() => null)
        setError(typeof data?.detail === 'string' ? data.detail : 'Проверьте выбранную роль и обновите страницу')
        return
      }
      setDraft('')
      setReply(null)
      const recommendations = /^!рек(?:\s|$)/i.test(text)
      void queryClient.invalidateQueries({ predicate: q =>
        ['chat-logs', 'bot-commands', 'command-usage'].includes(String(q.queryKey[0]))
        || (recommendations && ['recommendations', 'games', 'releases'].includes(String(q.queryKey[0]))),
      })
    } catch {
      setError('Нет связи с локальным API. Проверьте историю перед повтором.')
    } finally {
      setSending(false)
      input.current?.focus()
    }
  }

  const byId = new Map(lines.map(line => [line.id, line]))

  return <section className="sc-panel" aria-label="Симулятор Twitch-чата">
    <div className="sc-head">
      <div><strong>Чат канала</strong>
        <span className={offline || !enabled ? 'sc-warn' : 'sc-live'}>
          {offline ? 'Нет связи' : enabled ? 'Бот включён' : 'Бот выключен'}
        </span>
      </div>
      <button onClick={close} aria-label="Закрыть чат">×</button>
    </div>
    <div className="sc-log" role="log" ref={log} onScroll={e => {
      const el = e.currentTarget
      follow.current = el.scrollHeight - el.clientHeight - el.scrollTop < 40
    }}>
      <p className="sc-caption">Локальный канал · без отправки в Twitch</p>
      {lines.length === 0 && <p>Напишите сообщение или выберите команду ниже. Для проверки !r отправьте Ghbdtn и ответьте на него командой !r.</p>}
      {lines.map(item => {
        const parent = item.reply_to && byId.get(item.reply_to)
        return <div key={item.id} className={'sc-line sc-' + item.kind}>
          {parent && <small>↳ <UserName login={parent.name}>{parent.name}</UserName> · {parent.text}</small>}
          <time>{clock.format(new Date(item.time))}</time>
          <b><UserName login={item.name}>{item.name}</UserName></b> {item.text}
          {item.kind !== 'system' && !!actor &&
            <button disabled={sending} title="Ответить" aria-label={'Ответить ' + item.name}
              onClick={() => { setReply(item); input.current?.focus() }}>↩</button>}
        </div>
      })}
    </div>
    <div className="sc-compose">
      {!actor ? <p>Выберите тестового пользователя в жёлтой панели, чтобы писать в чат.</p> : <>
        <div className="sc-actions">
          <select aria-label="Команды бота" disabled={sending} value="" onChange={e => compose(e.target.value)}>
            <option value="" disabled>Команды ({commands.length})</option>
            {commands.map(cmd => <option key={cmd.name} value={'!' + cmd.name + ' '}>
              {cmd.description}{cmd.aliases.length ? ' · ' + cmd.aliases.join(', ') : ''}
            </option>)}
          </select>
          {(enabled ? examples : ['!старт']).map(text =>
            <button key={text} disabled={sending} onClick={() => compose(text)} title={text}>{text.split(' ')[0]}</button>)}
        </div>
        {reply && <button className="sc-reply" disabled={sending} onClick={() => setReply(null)}>
          × Ответ <UserName login={reply.name}>{reply.name}</UserName> · {reply.text}
        </button>}
        <form onSubmit={e => { e.preventDefault(); void submit() }}>
          <input ref={input} aria-label="Сообщение в чат" maxLength={500} value={draft}
            readOnly={sending} placeholder="Сообщение или !команда" onChange={e => setDraft(e.target.value)} />
          <button disabled={!draft.trim() || sending || offline} type="submit">Отправить</button>
        </form>
      </>}
      {error && <p role="alert">{error}</p>}
      {(pending > 0 || sending) && <small role="status">Обработка сообщения…</small>}
    </div>
  </section>
}
