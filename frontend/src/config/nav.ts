export interface NavTab {
  key: string
  label: string
  /** Маршрут по умолчанию для вкладки. */
  to: string
  /** Префиксы путей, при которых вкладка считается активной (группировка страниц). */
  bases: string[]
  /** Включена ли вкладка (остальные — задел, скрыты до реализации). */
  enabled: boolean
}

/** Разделы вкладки «Статистика» (левая панель). */
export type StatsSection = 'games' | 'streams' | 'releases' | 'recommendations' | 'movies' | 'hltb' | 'calendar'

export interface StatsTab {
  key: StatsSection
  label: string
  to: string
  /** Не переводить подпись в верхний регистр (брендованные названия). */
  noUppercase?: boolean
}

export const STATS_TABS: StatsTab[] = [
  { key: 'streams', label: 'Стримы', to: '/tabula/streams' },
  { key: 'games', label: 'Игры', to: '/tabula/games' },
  { key: 'releases', label: 'Релизы', to: '/tabula/releases' },
  { key: 'recommendations', label: 'Советы', to: '/tabula/recs' },
  { key: 'movies', label: 'Фильмы', to: '/tabula/movies' },
  { key: 'hltb', label: 'HowLongToBeat', to: '/tabula/hltb', noUppercase: true },
  { key: 'calendar', label: 'Календарь', to: '/tabula/calendar' },
]

/** Разделы вкладки «Админка» (левая панель). */
export type AdminSection = 'management' | 'connections' | 'telegram' | 'links'

export interface AdminTab {
  key: AdminSection
  label: string
  to: string
}

export const ADMIN_TABS: AdminTab[] = [
  { key: 'management', label: 'Управление', to: '/tabula/admin/management' },
  { key: 'telegram', label: 'Telegram', to: '/tabula/admin/telegram' },
  { key: 'connections', label: 'Подключения', to: '/tabula/admin/connections' },
  { key: 'links', label: 'Ссылки', to: '/tabula/admin/links' },
]

/** Подразделы раздела «Telegram» (переключатели под шапкой). */
export type TelegramTab = 'start' | 'during' | 'end'

export interface TelegramTabDef {
  key: TelegramTab
  label: string
  /** Значение query-параметра `tab` в URL. */
  param: string
}

export const TELEGRAM_TABS: TelegramTabDef[] = [
  { key: 'start', label: 'Старт стрима', param: 'start' },
  { key: 'during', label: 'Во время стрима', param: 'during' },
  { key: 'end', label: 'Конец стрима', param: 'end' },
]

/** Разделы вкладки «Бот» (левая панель). */
export type BotSection = 'commands' | 'logs' | 'vip' | 'seventv'

export interface BotTab {
  key: BotSection
  label: string
  to: string
  noUppercase?: boolean
}

export const BOT_TABS: BotTab[] = [
  { key: 'commands', label: 'Команды', to: '/tabula/commands' },
  { key: 'logs', label: 'Логи', to: '/tabula/logs' },
  { key: 'vip', label: 'VIP', to: '/tabula/admin/vip' },
  { key: 'seventv', label: '7TV', to: '/tabula/admin/7tv' },
]

/** Разделы вкладки «Медиа» (левая панель). */
export const EVENT_TABS = [{ key: 'ng2027', label: 'НГ2027', to: '/tabula/ng2027' }]

export type MediaSection = 'recordings' | 'clips'

export interface MediaTab {
  key: MediaSection
  label: string
  to: string
}

export const MEDIA_TABS: MediaTab[] = [
  { key: 'recordings', label: 'Записи', to: '/tabula/recordings' },
  { key: 'clips', label: 'Клипы', to: '/tabula/clips' },
]

/** Подраздел, открытый по умолчанию при переходе в «Telegram». */
export const DEFAULT_TELEGRAM_TAB: TelegramTab = 'end'

export const INTERACTIVE_TABS = [{key:'lotto',label:'Лото',to:'/tabula/lotto'}]

const SECTION_TABS = {
  stats: STATS_TABS,
  bot: BOT_TABS,
  media: MEDIA_TABS,
  events: EVENT_TABS,
  interactive: INTERACTIVE_TABS,
}

const GROUP_LABELS = {
  stats: 'Статистика',
  bot: 'Бот',
  media: 'Медиа',
  events: 'Ивенты',
  interactive: 'Интерактив',
}

type NavGroup = keyof typeof SECTION_TABS

export const NAV_TABS = (Object.keys(SECTION_TABS) as NavGroup[]).map((key) => ({
  key,
  label: GROUP_LABELS[key],
  to: SECTION_TABS[key][0].to,
  bases: SECTION_TABS[key].map((tab) => tab.to),
  enabled: true,
})) satisfies NavTab[]

export function activeNavGroup(pathname: string): NavGroup | undefined {
  return NAV_TABS.find((group) =>
    group.bases.some((base) => pathname === base || pathname.startsWith(base + '/')),
  )?.key
}

export function sectionTabs(pathname: string, isAuthenticated: boolean, isAdmin: boolean) {
  const group = activeNavGroup(pathname) ?? 'stats'
  return SECTION_TABS[group].filter((tab) =>
    (!['vip', 'seventv'].includes(tab.key) || isAdmin) && (tab.key !== 'logs' || isAuthenticated),
  )
}
