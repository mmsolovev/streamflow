import { createElement } from 'react'
import { createRoot } from 'react-dom/client'
import { TelegramPanel } from './sandbox-telegram'
import { SourcesPanel } from './sandbox-sources'
import { StreamPanel } from './sandbox-stream'
import { Chat } from './sandbox-chat'

// Injected only by the local development server.
const bar = document.createElement('aside')
bar.style.cssText = 'position:sticky;top:0;z-index:49;background:#fcc75c;color:#211a0d;display:flex;align-items:center;justify-content:center;gap:10px;height:38px;font:600 13px system-ui'
const dashboard = location.pathname === '/dev' || location.pathname === '/dev/'
const home = document.createElement('a')
home.href = dashboard ? '/' : '/dev'
home.className = 'sc-home'
home.title = dashboard ? 'Вернуться на сайт' : 'Управление Sandbox'
home.textContent = dashboard ? '← Сайт' : '/dev'
const label = document.createElement('span')
label.textContent = 'SANDBOX'
const account = document.createElement('select')
account.setAttribute('aria-label', 'Тестовый пользователь')
account.style.cssText = 'background:#221e18;color:white;padding:4px 8px;border-radius:6px;max-width:51vw'
for (const name of ['Гость', 'Владелец', 'Стример', 'Администратор', 'Редактор', 'Зритель', 'Заблокированный']) {
  account.add(new Option(name, String(account.length)))
}
bar.append(home, label, account)
document.body.prepend(bar)
const showActor = mountPanels(bar, account)
const style = document.createElement('style')
style.textContent = 'header.sticky.top-0 { top:38px }'
document.head.append(style)
document.title = dashboard ? 'Sandbox · Управление' : '[Sandbox] ' + document.title

async function status() {
  const response = await fetch('/api/sandbox')
  if (!response.ok) throw new Error('Sandbox unavailable')
  return response.json() as Promise<{ current: number; csrf: string; profile: string }>
}

async function connect() {
  account.disabled = true
  try {
    const state = await status()
    label.textContent = 'SANDBOX · ' + state.profile
    account.value = String(state.current)
    showActor(state.current)
    account.disabled = false
    const url = new URL(location.href)
    if (url.searchParams.has('sandboxLogin')) {
      url.searchParams.delete('sandboxLogin')
      history.replaceState(null, '', url)
      account.focus()
      label.textContent = 'Sandbox · вход'
    }
  } catch {
    label.textContent = 'SANDBOX · ждём API'
    setTimeout(connect, 1500)
  }
}

account.onchange = async () => {
  account.disabled = true
  try {
    const { csrf } = await status()
    const response = await fetch('/api/sandbox/session/' + account.value, {
      method: 'POST', headers: { 'X-CSRF-Token': csrf },
    })
    if (!response.ok) throw new Error('Login failed')
    location.reload()
  } catch {
    label.textContent = 'Ошибка входа'
    setTimeout(connect, 1500)
  }
}
// Refresh stale React Query data after an API restart, without polling the database.
let revision: string | undefined
async function watchApi() {
  try {
    const response = await fetch('/api/sandbox/revision')
    if (response.ok) {
      if (account.value !== '0' && !document.cookie.includes('sf_sandbox_csrf=') && !account.disabled) {
        void connect()
      }
      const next = (await response.json() as { revision: string }).revision
      if (revision && revision !== next) location.reload()
      revision = next
    }
  } catch {
    // The supervisor restarts the API during Python edits.
  } finally {
    setTimeout(watchApi, 2500)
  }
}
void watchApi()
window.addEventListener('focus', connect)
void connect()

// Keep links in the test environment, including external profile and media links.
function localLinks(event: MouseEvent) {
  const link = event.target instanceof Element && event.target.closest('a[href]')
  if (link && new URL(link.getAttribute('href')!, location.href).origin !== location.origin) {
    event.preventDefault()
    event.stopImmediatePropagation()
    label.textContent = 'Внешняя ссылка отключена'
    setTimeout(connect, 1600)
  }
}
document.addEventListener('click', localLinks, true)
document.addEventListener('auxclick', localLinks, true)

function mountPanels(bar: HTMLElement, account: HTMLSelectElement) {
  const container = document.createElement('div')
  document.body.append(container)
  const root = createRoot(container)
  const panels = { chat: Chat, stream: StreamPanel, telegram: TelegramPanel, sources: SourcesPanel }
  type Panel = keyof typeof panels
  const labels = { chat: 'Чат', stream: 'Эфир', telegram: 'Telegram', sources: 'API' }
  const buttons = new Map<Panel, HTMLButtonElement>()
  const saved = sessionStorage.getItem('sandbox-panel')
  let panel: Panel | null = !dashboard && saved && Object.hasOwn(panels, saved) ? saved as Panel : null
  let actor = 0
  for (const name of Object.keys(panels) as Panel[]) {
    const button = document.createElement('button')
    button.textContent = labels[name]
    if (name === 'sources') button.title = 'Внешние интеграции'
    button.className = 'sc-toggle'
    button.onclick = () => { panel = panel === name ? null : name; render() }
    buttons.set(name, button)
    bar.append(button)
  }
  account.style.maxWidth = '28vw'
  function close() {
    if (panel) buttons.get(panel)?.focus()
    panel = null
    render()
  }
  function render() {
    buttons.forEach((button, name) => button.setAttribute('aria-expanded', String(panel === name)))
    if (!dashboard) sessionStorage.setItem('sandbox-panel', panel ?? '')
    root.render(panel ? createElement(panels[panel], { actor, close }) : null)
  }
  if (dashboard) {
    void import('./sandbox-dashboard').then(({ Dashboard }) => {
      const page = createRoot(document.getElementById('root')!)
      page.render(createElement(Dashboard, {
        open: (name: Panel) => { panel = name; render() },
      }))
    })
  }
  render()
  return (id: number) => { actor = id; render() }
}
