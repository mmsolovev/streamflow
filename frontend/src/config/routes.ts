export const TABULA_ROOT = '/tabula'
export const TABULA_HOME = '/tabula/streams'

const legacyPages = new Map([
  ['/recommendations', '/recs'],
  ['/media', '/recordings'],
  ['/media/recordings', '/recordings'],
  ['/media/clips', '/clips'],
  ['/bot', '/commands'],
  ['/bot/commands', '/commands'],
  ['/bot/logs', '/logs'],
  ['/bot/vip', '/admin/vip'],
  ['/bot/7tv', '/admin/7tv'],
  ['/events', '/ng2027'],
  ['/events/ng2027', '/ng2027'],
  ['/interactive', '/lotto'],
  ['/interactive/lotto', '/lotto'],
  ['/admin', '/admin/management'],
])

const tabulaPages = new Set([
  '/games', '/streams', '/calendar', '/releases', '/recs', '/movies', '/hltb',
  '/privacy', '/recordings', '/clips', '/commands', '/logs', '/ng2027', '/lotto',
  '/admin/management', '/admin/connections', '/admin/telegram', '/admin/links',
  '/admin/vip', '/admin/7tv',
])

/** Translate an old web page path, leaving API, assets and unknown paths alone. */
export function tabulaRedirect(pathname: string): string | null {
  const path = pathname.replace(/\/+$/, '')
  if (!path || path === TABULA_ROOT) return TABULA_HOME
  const prefixed = path.startsWith(TABULA_ROOT + '/')
  const relative = prefixed ? path.slice(TABULA_ROOT.length) : path
  const alias = legacyPages.get(relative)
  if (alias) return TABULA_ROOT + alias

  const command = /^\/bot(\/commands\/[^/]+)$/.exec(relative)
  if (command) return TABULA_ROOT + command[1]

  const stats = /^\/(?:stats|statistic|statistics)(\/[^/]+)?$/.exec(relative)
  if (stats) {
    const section = stats[1]
    if (section === '/recommendations') return TABULA_ROOT + '/recs'
    return section && /^\/(?:games|streams|calendar|releases|recs|movies|hltb)$/.test(section)
      ? TABULA_ROOT + section
      : TABULA_HOME
  }
  if (relative.startsWith('/stats/')) return TABULA_HOME

  if (!prefixed && (tabulaPages.has(relative) || /^\/(?:games|commands)\/[^/]+$/.test(relative))) {
    return TABULA_ROOT + relative
  }
  return null
}
