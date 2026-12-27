import { expect, test as base } from '@playwright/test'
import type { components } from '../src/api/schema.d.ts'

export { expect }

type Schema = components['schemas']

const started = '2026-01-12T16:00:00'
const common = {
  streams_count: 1,
  last_stream: started,
  hours: 2,
  duration_minutes: 120,
  liked: false,
  completed: false,
  cover_url: null,
  hltb_all_styles: 5,
  steam_url: 'https://store.steampowered.com/app/1145360/',
  review_links: [],
}
export const games: Schema['GameView'][] = [
  { ...common, id: 41, name: 'Hades', rank: 1, tags: 'Action' },
  { ...common, id: 52, name: 'Portal', rank: 2, tags: 'Puzzle', steam_url: null },
]
const stream: Schema['StreamView'] = {
  id: 75,
  title: 'Первый эфир',
  started_at: started,
  ended_at: '2026-01-12T18:00:00',
  games: ['Hades'],
  tags: [],
  participants: [],
  vod_url: null,
  vod_urls: [],
  avg_viewers: 10,
  max_viewers: 25,
  duration_minutes: 120,
  duration_hours: 2,
}

function list(items: unknown[], total = items.length) {
  return {
    items,
    total: items.length,
    total_all: total,
    aggregates: {},
    limit: 100,
    offset: 0,
  }
}

const filters = { tags: ['Action', 'Puzzle'], platforms: [], recommenders: [] }
const details: Schema['GameDetail'] = {
  ...games[0],
  genres: ['Action'],
  platforms: ['PC'],
  slug: 'hades',
  game_type: null,
  hltb_id: '62941',
  streams: [stream],
  streams_total: 1,
  in_games: true,
  in_releases: false,
  in_recommendations: false,
  interested: false,
  recommenders_count: 0,
  recommenders_list: [],
}
const suggestion = {
  id: 84,
  steam_url: null,
  cover_url: null,
  description_ru: null,
  description_en: null,
  release_date: '2020-01-01',
  release_delta_days: -10,
  recommenders: 'viewer',
  recommenders_list: [],
  tags: 'Action',
}
export function recommendation(
  id: number,
  title: string,
  login: string,
): Schema['RecommendationView'] {
  return {
    ...suggestion,
    id,
    title,
    votes_count: 1,
    status: 'released',
    igdb_score: 80,
    recommenders: login,
    recommenders_list: [
      { user_login: login, display_name: login, recommendation_note: null },
    ],
  }
}
const responses: Record<string, unknown> = {
  '/games/covers': [],
  '/users/search': list([{ login: 'target', display_name: 'Другой зритель' }]),
  '/meta/channel': {
    login: 'demo',
    display_name: 'Demo',
    profile_image_url: null,
    is_live: false,
  },
  '/games/filters': filters,
  [`/games/${details.id}`]: details,
  [`/games/${details.id}/streams`]: list([stream]),
  '/games/current-stream': [],
  '/streams': list([stream]),
  '/streams/current': null,
  '/streams/filters': { tags: [], dates: ['2026-01-12'], participants: [] },
  '/hltb': list([{ id: 41, name: 'Hades', all_styles: 5 }]),
  '/releases': list([
    {
      ...suggestion,
      name: 'Upcoming',
      release_date: '2099-01-01',
      release_delta_days: 100,
      interested: false,
    },
  ]),
  '/releases/filters': filters,
  '/recommendations/filters': filters,
  '/media/social-links': [],
  '/media/clips': list([]),
  '/media/filters': { games: [], creators: [], streams: [] },
}

type Role = 'admin' | 'editor' | 'user' | 'guest'
function user(role: Exclude<Role, 'guest'>): Schema['UserView'] {
  const admin = role === 'admin'
  return {
    id: 7,
    login: 'tester',
    display_name: 'Tester',
    role,
    display_role: role,
    capabilities: admin
      ? ['recommend', 'admin_commands', 'edit_tables']
      : role === 'editor'
        ? ['recommend', 'edit_tables']
        : ['recommend'],
    is_twitch_banned: false,
    is_service_banned: false,
    can_write: true,
    is_streamer: false,
    is_admin: admin,
  }
}

class MockApi {
  role: Role = 'guest'
  catalog = [...games]
  recommendations = [recommendation(84, 'Inside', 'viewer')]
  gamesReady: Promise<void> = Promise.resolve()
}

export const test = base.extend<{ api: MockApi }>({
  api: async ({ context, baseURL }, run) => {
    await context.addCookies([
      { url: baseURL!, name: 'backend_csrf_token', value: 'test-csrf' },
    ])
    await run(new MockApi())
  },
  page: async ({ page, context, baseURL, api }, run) => {
    const unexpected: string[] = []
    page.on('pageerror', (error) => unexpected.push(error.message))
    context.on('request', (request) => {
      if (
        ['POST', 'DELETE', 'PATCH', 'PUT'].includes(request.method()) &&
        request.headers()['x-csrf-token'] !== 'test-csrf'
      ) {
        unexpected.push(
          'Нет CSRF-токена: ' + request.method() + ' ' + new URL(request.url()).pathname,
        )
      }
    })
    await context.route('**/*', async (route) => {
      const request = route.request()
      const url = new URL(request.url())
      if (url.origin !== baseURL) {
        if (['fetch', 'xhr', 'document'].includes(request.resourceType()))
          unexpected.push(url.origin)
        return route.abort()
      }
      if (!url.pathname.startsWith('/api/')) return route.continue()
      const path = url.pathname.replace(/^\/api\/v1/, '')
      if (request.method() === 'GET') {
        if (path === '/auth/me' && api.role !== 'guest')
          return route.fulfill({ json: user(api.role) })
        if (path === '/auth/me')
          return route.fulfill({
            status: 401,
            json: { detail: { code: 'unauthorized', message: 'Войдите' } },
          })
        if (path === '/recommendations')
          return route.fulfill({ json: list(api.recommendations) })
        if (path === '/recommendations/search' && url.searchParams.has('query')) {
          const query = url.searchParams.get('query')
          return route.fulfill({
            json: {
              query,
              candidates:
                query === 'Celeste'
                  ? [{ igdb_id: '991', title: 'Celeste', release_year: 2018 }]
                  : [],
            },
          })
        }
        if (path === '/games') {
          await api.gamesReady
          const search = url.searchParams.get('search')?.toLowerCase() ?? ''
          const tags = url.searchParams
            .getAll('filters')
            .filter((key) => key.startsWith('tag:'))
          const items = api.catalog.filter(
            (game) =>
              game.name.toLowerCase().includes(search) &&
              (!tags.length || tags.includes('tag:' + game.tags)),
          )
          const limit = Number(url.searchParams.get('limit') ?? 100)
          const offset = Number(url.searchParams.get('offset'))
          return route.fulfill({
            json: {
              ...list(items, api.catalog.length),
              limit,
              offset,
              items: items.slice(offset, offset + limit),
            },
          })
        }
        if (Object.hasOwn(responses, path))
          return route.fulfill({ json: responses[path] })
      }
      unexpected.push(request.method() + ' ' + url.pathname)
      return route.fulfill({
        status: 501,
        json: { detail: { code: 'unexpected', message: path } },
      })
    })
    await run(page)
    expect(unexpected, 'Ошибки страницы или непредусмотренные запросы').toEqual([])
  },
})
