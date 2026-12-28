import { describe, expect, it } from 'vitest'

import { activeNavGroup, sectionTabs } from './nav'
import { tabulaRedirect } from './routes'

describe('маршруты Tabula', () => {
  it.each([
    ['/', '/tabula/streams'],
    ['/tabula/', '/tabula/streams'],
    ['/streams', '/tabula/streams'],
    ['/recommendations', '/tabula/recs'],
    ['/tabula/recommendations', '/tabula/recs'],
    ['/stats/recommendations', '/tabula/recs'],
    ['/recs', '/tabula/recs'],
    ['/games/41', '/tabula/games/41'],
    ['/stats/games', '/tabula/games'],
    ['/tabula/statistic/streams', '/tabula/streams'],
    ['/media/clips', '/tabula/clips'],
    ['/tabula/media/recordings', '/tabula/recordings'],
    ['/bot/commands/%D1%80%D0%B5%D0%BA', '/tabula/commands/%D1%80%D0%B5%D0%BA'],
    ['/bot/vip', '/tabula/admin/vip'],
    ['/bot/7tv', '/tabula/admin/7tv'],
    ['/admin/telegram', '/tabula/admin/telegram'],
    ['/tabula/admin', '/tabula/admin/management'],
    ['/events/ng2027', '/tabula/ng2027'],
    ['/interactive/lotto', '/tabula/lotto'],
  ])('перенаправляет %s в %s', (oldPath, newPath) => {
    expect(tabulaRedirect(oldPath)).toBe(newPath)
  })

  it.each(['/tabula/recs', '/tabula/games/41', '/api/v1/admin/links', '/dev', '/images/tabula.png', '/unknown'])(
    'не перенаправляет %s',
    (path) => expect(tabulaRedirect(path)).toBeNull(),
  )

  it('группирует плоские маршруты и скрывает недоступные вкладки', () => {
    expect(activeNavGroup('/tabula/commands/test')).toBe('bot')
    expect(activeNavGroup('/tabula/admin/7tv')).toBe('bot')
    expect(activeNavGroup('/tabula/clips')).toBe('media')
    expect(activeNavGroup('/tabula/ng2027')).toBe('events')
    expect(activeNavGroup('/tabula/lotto')).toBe('interactive')
    expect(sectionTabs('/tabula/commands/test', false, false).map((tab) => tab.key)).toEqual(['commands'])
    expect(sectionTabs('/tabula/logs', true, false).map((tab) => tab.key)).toEqual(['commands', 'logs'])
    expect(sectionTabs('/tabula/admin/vip', true, true).map((tab) => tab.key)).toContain('vip')
  })
})
