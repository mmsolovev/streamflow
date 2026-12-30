import { expect, test } from './fixtures.ts'

test('список VIP, фильтры и отдельное управление кражей', async ({ page, api }) => {
  api.role = 'admin'
  let enabled = false
  let changes = 0
  await page.route('**/api/v1/auth/streamer/status', (route) =>
    route.fulfill({ json: {} }),
  )
  await page.route('**/api/v1/vip/status', (route) => {
    if (route.request().method() === 'PATCH') {
      enabled = route.request().postDataJSON().enabled
      changes++
    }
    return route.fulfill({
      json: {
        enabled,
        token_connected: true,
        mode: 'steal',
        pool_size: 1,
        pool_active: 1,
        base_reward_cost: 5000,
        steal_costs: { 20: 100, 40: 200, 60: 300, 80: 400 },
        timeouts: { 20: 120, 40: 90, 60: 60, 80: 30 },
      },
    })
  })
  await page.route('**/api/v1/vip/members', (route) =>
    route.fulfill({
      json: {
        checked_at: '2026-12-24T15:00:00',
        missing: 0,
        members: [
          {
            twitch_id: '1',
            login: 'owl',
            name: 'PixelOwl',
            source: 'pool',
            position: 1,
            granted_at: '2026-12-22T10:00:00',
            expires_at: null,
          },
          {
            twitch_id: '2',
            login: 'cat',
            name: 'AstroCat',
            source: 'lotto',
            position: null,
            granted_at: '2026-12-24T11:20:00',
            expires_at: '2030-12-31T11:20:00',
          },
          {
            twitch_id: '3',
            login: 'fox',
            name: 'BlueFox',
            source: 'external',
            position: null,
            granted_at: null,
            expires_at: null,
          },
        ],
      },
    }),
  )
  await page.goto('/tabula/admin/vip')
  await expect(page.getByText('PixelOwl')).toBeVisible()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await page.getByRole('button', { name: /Выдал бот/ }).click()
  await expect(page.getByText('BlueFox')).toHaveCount(0)
  await page.getByLabel('Поиск VIP').fill('@cat')
  await expect(page.getByText('PixelOwl')).toHaveCount(0)
  await expect(page.getByText('AstroCat')).toBeVisible()
  await page.getByLabel('Поиск VIP').clear()
  await page.getByRole('button', { name: /Воровство випок/ }).click()
  const toggle = page.getByRole('button', { name: /Включить или выключить/ })
  await expect(toggle).toHaveAttribute('aria-pressed', 'false')
  expect(changes).toBe(0)
  await toggle.click()
  await expect(toggle).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.press('Escape')
  await expect(page.getByText('Доступна кража')).toBeVisible()
  expect(changes).toBe(1)
  await page.setViewportSize({ width: 390, height: 844 })
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390)
})
