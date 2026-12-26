import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { queryClient } from '@/app/queryClient'
import { readCsrfToken } from '@/lib/csrf'
import './sandbox-sources.css'

const url = '/api/sandbox/sources'
const names = { twitch: 'Twitch', igdb: 'IGDB', hltb: 'HLTB', gpt: 'GPT', sheets: 'Sheets' }
const hints = {
  twitch: 'Категории для импорта и поиск VOD в Telegram',
  igdb: 'Карточки игр и поиск в «Советах»',
  hltb: 'Длительность в карточке игры и !hltb',
  gpt: 'Описания при импорте и !gpt',
  sheets: 'Выгрузка в локальную таблицу',
}
type Provider = keyof typeof names
type Scenario = { mode: string; delay_ms: number; once: boolean }
type State = {
  scenarios: Record<Provider, Scenario>
  running: string | null
  games: { id: number; title: string }[]
  sheet: { rank: number; title: string; hours: number; hltb: number | '' }[]
  log: { id: number; action: string; provider: Provider; result: string; ms: number; time: string }[]
}

async function read(signal: AbortSignal): Promise<State | null> {
  const response = await fetch(url, { signal })
  if ([401, 403].includes(response.status)) return null
  if (!response.ok) throw new Error()
  return response.json()
}

export function SourcesPanel({ actor, close }: { actor: number; close: () => void }) {
  const [pending, setPending] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const { data, refetch, isError } = useQuery({
    queryKey: ['sandbox-sources', actor], enabled: !!actor, staleTime: 0,
    queryFn: ({ signal }) => read(signal),
    refetchInterval: query => query.state.data ? 2000 : false,
  }, queryClient)
  useEffect(() => {
    function escape(event: KeyboardEvent) {
      if (event.key === 'Escape') close()
    }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [close])

  async function send(action: string, scenario?: Scenario) {
    if (pending) return
    setPending(action)
    setError('')
    setMessage('')
    if (scenario && data) {
      queryClient.setQueryData(['sandbox-sources', actor], {
        ...data, scenarios: { ...data.scenarios, [action]: scenario },
      })
    }
    try {
      const response = await fetch(url + '/' + action, {
        method: scenario ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': readCsrfToken() ?? '' },
        body: JSON.stringify(scenario),
      })
      const result = await response.json()
      if (!response.ok) {
        const detail = result.detail?.message ?? result.detail
        setError(typeof detail === 'string' ? detail : 'Проверьте права и параметры.')
      } else {
        setMessage(result.message ?? '')
        if (action === 'import') void queryClient.invalidateQueries()
      }
    } catch {
      setError('Нет связи с API. Проверьте журнал перед повтором.')
    } finally {
      await refetch()
      setPending('')
    }
  }

  function row(provider: Provider, scenario: Scenario) {
    const label = names[provider]
    const change = (patch: Partial<Scenario>) => send(provider, { ...scenario, ...patch })
    return <div className="sx-rule" key={provider}>
      <b>{label}</b>
      <select aria-label={label + ' · ответ'} value={scenario.mode} onChange={e => change({ mode: e.target.value })}>
        <option value="ok">Успех</option>
        <option value="429">429 · лимит</option>
        <option value="503">503 · сбой</option>
        <option value="timeout">Таймаут</option>
      </select>
      <select aria-label={label + ' · задержка'} value={scenario.delay_ms} onChange={e => change({ delay_ms: Number(e.target.value) })}>
        {[0, 250, 1000, 3000].map(ms => <option key={ms} value={ms}>{ms} мс</option>)}
      </select>
      <label><input type="checkbox" checked={scenario.once} onChange={e => change({ once: e.target.checked })} /> 1 раз</label>
      <small>{hints[provider]}</small>
    </div>
  }

  return <section className="sc-panel ss-panel sx-panel" aria-label="Внешние интеграции">
    <div className="sc-head">
      <strong>Интеграции <span className="sc-live">Локально</span></strong>
      <button onClick={close} aria-label="Закрыть интеграции">×</button>
    </div>
    {error || isError ? <div role="alert">{error || 'Не удалось загрузить сценарии'}</div> :
      (message || pending || data?.running) && <div role="status">{message || 'Выполняется…'}</div>}
    <div className="sc-log">
      {(!actor || data === null) && <p>Выберите администратора, владельца или стримера для управления источниками.</p>}
      {actor > 0 && data && <>
        <fieldset disabled={!!pending || !!data.running}>
          <p>Настройки общие для всех окон. «1 раз» действует на ближайший вызов источника.</p>
          {(Object.keys(names) as Provider[]).map(key => row(key, data.scenarios[key]))}
          <div className="ss-row">
            <button onClick={() => send('reset')}>Сбросить сбои и задержки</button>
          </div>
          <h3>Тестовый каталог</h3>
          <p>Импорт трёх игр из Twitch с данными IGDB, HLTB и GPT. Выгрузка до 20 игр в локальную копию Sheets.</p>
          <div className="ss-row">
            <button className="sx-import" onClick={() => send('import')}>Импорт игр</button>
            <button onClick={() => send('export')}>Выгрузить в Sheets</button>
          </div>
        </fieldset>
        {data.games.map(game => <a key={game.id} href={'/games/' + game.id} onClick={close}>{game.title} ↗</a>)}
        {!!data.sheet.length && <details>
          <summary>Sheets · {data.sheet.length} строк</summary>
          <table>
            <thead><tr><th>№</th><th>Игра</th><th>Эфир, ч</th><th>HLTB, ч</th></tr></thead>
            <tbody>{data.sheet.map(row => <tr key={row.rank}>
              <td>{row.rank}</td><td>{row.title}</td><td>{row.hours}</td><td>{row.hltb || '—'}</td>
            </tr>)}</tbody>
          </table>
        </details>}
        <h3>Журнал запросов</h3>
        {!data.log.length && <small>В этом запуске ещё нет запросов.</small>}
        {data.log.map(item => <div className="sc-line" key={item.id}>
          <time>{new Date(item.time).toLocaleTimeString()}</time>
          <b>{names[item.provider]}</b>{item.action}
          <small className={item.result === 'ok' ? '' : 'sx-failure'}>
            {item.result === 'pending' ? 'Ожидание…' : item.result + ' · ' + item.ms + ' мс'}
          </small>
        </div>)}
      </>}
    </div>
  </section>
}
