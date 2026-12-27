import { test, expect } from '@playwright/test'
import { createServer } from 'vite'

test('локальный /dev загружает панели Sandbox и аватар без рабочего API', async ({ page }) => {
  const previous = process.env.SANDBOX_KEY
  process.env.SANDBOX_KEY = 'playwright-local'
  const server = await createServer({
    mode: 'sandbox',
    envDir: false,
    cacheDir: 'node_modules/.vite-e2e-sandbox',
    server: { host: '127.0.0.1', port: 0, hmr: false },
    plugins: [{
      name: 'isolate-sandbox-api',
      configResolved(config) {
        config.server.proxy = undefined
      },
    }],
  })
  try {
    await server.listen()
    const origin = new URL(server.resolvedUrls!.local[0]).origin
    const errors: string[] = []
    page.on('pageerror', (error) => errors.push(error.message))
    await page.route('**/*', (route) => {
      const url = new URL(route.request().url())
      if (url.origin !== origin) return route.abort()
      if (!url.pathname.startsWith('/api/')) return route.continue()
      switch (url.pathname) {
        case '/api/sandbox':
          return route.fulfill({ json: { current: 0, profile: 'demo', csrf: 'test' } })
        case '/api/sandbox/revision':
          return route.fulfill({ json: { revision: 'test' } })
        case '/api/sandbox/dashboard':
          return route.fulfill({ json: {
            profile: 'demo', postgres: '16', uptime: 10, actor: 0, events: [],
            chat: { enabled: true, messages: 0 }, stream: { live: false },
          } })
        default:
          errors.push(url.pathname)
          return route.abort()
      }
    })
    await page.goto(origin + '/dev')
    await expect(page.getByRole('heading', { name: 'Управление стендом' })).toBeVisible()
    await expect(page.getByText('SANDBOX · demo', { exact: true })).toBeVisible()
    await page.goto(origin + '/sandbox/avatar.svg')
    await expect(page.locator('svg')).toHaveCount(1)
    expect(errors).toEqual([])
  } finally {
    await server.close()
    if (previous === undefined) delete process.env.SANDBOX_KEY
    else process.env.SANDBOX_KEY = previous
  }
})
