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

export const NAV_TABS: NavTab[] = [
  {
    key: 'stats',
    label: 'Статистика',
    to: '/streams',
    bases: ['/games', '/streams', '/releases', '/recommendations', '/movies', '/hltb', '/calendar'],
    enabled: true,
  },
  {
    key: 'bot',
    label: 'Бот',
    to: '/bot/commands',
    bases: ['/bot'],
    enabled: true,
  },
  {
    key: 'media',
    label: 'Медиа',
    to: '/media/recordings',
    bases: ['/media'],
    enabled: true,
  },
  {
    key: 'events',
    label: 'Ивенты',
    to: '/events',
    bases: ['/events'],
    enabled: true,
  },
  {
    key: 'interactive',
    label: 'Интерактив',
    to: '/interactive',
    bases: ['/interactive'],
    enabled: true,
  },
]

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
  { key: 'streams', label: 'Стримы', to: '/streams' },
  { key: 'games', label: 'Игры', to: '/games' },
  { key: 'releases', label: 'Релизы', to: '/releases' },
  { key: 'recommendations', label: 'Советы', to: '/recommendations' },
  { key: 'movies', label: 'Фильмы', to: '/movies' },
  { key: 'hltb', label: 'HowLongToBeat', to: '/hltb', noUppercase: true },
  { key: 'calendar', label: 'Календарь', to: '/calendar' },
]

/** Разделы вкладки «Админка» (левая панель). */
export type AdminSection = 'management' | 'connections' | 'telegram' | 'links'

export interface AdminTab {
  key: AdminSection
  label: string
  to: string
}

export const ADMIN_TABS: AdminTab[] = [
  { key: 'management', label: 'Управление', to: '/admin/management' },
  { key: 'telegram', label: 'Telegram', to: '/admin/telegram' },
  { key: 'connections', label: 'Подключения', to: '/admin/connections' },
  { key: 'links', label: 'Ссылки', to: '/admin/links' },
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
  { key: 'commands', label: 'Команды', to: '/bot/commands' },
  { key: 'logs', label: 'Логи', to: '/bot/logs' },
  { key: 'vip', label: 'VIP', to: '/bot/vip' },
  { key: 'seventv', label: '7TV', to: '/bot/7tv' },
]

/** Разделы вкладки «Медиа» (левая панель). */
export const EVENT_TABS = [{ key: 'ng2027', label: 'НГ2027', to: '/events/ng2027' }]

export type MediaSection = 'recordings' | 'clips'

export interface MediaTab {
  key: MediaSection
  label: string
  to: string
}

export const MEDIA_TABS: MediaTab[] = [
  { key: 'recordings', label: 'Записи', to: '/media/recordings' },
  { key: 'clips', label: 'Клипы', to: '/media/clips' },
]

/** Подраздел, открытый по умолчанию при переходе в «Telegram». */
export const DEFAULT_TELEGRAM_TAB: TelegramTab = 'end'

export const INTERACTIVE_TABS = [{key:'lotto',label:'Лото',to:'/interactive/lotto'}]
