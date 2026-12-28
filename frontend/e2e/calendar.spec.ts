import { expect, test } from './fixtures.ts'

test.use({ timezoneId: 'Europe/Moscow' })
test.beforeEach(async ({ page }) => {
  await page.route('**/api/v1/calendar?*', (route) =>
    route.fulfill({
      json: [
        {
          kind: 'streams',
          id: 75,
          title: 'Первый эфир',
          starts_at: '2026-01-11T22:30:00',
        },
        { kind: 'releases', id: 84, title: 'Upcoming', starts_at: '2026-01-12T00:00:00' },
      ],
    }),
  )
  await page.route('**/api/v1/calendar/holidays?*', (route) =>
    route.fulfill({
      json: {
        '2026-01-12': [
          { name: 'День тестов', desc: 'Проверка календаря' },
          { name: 'День кода', desc: '' },
        ],
      },
    }),
  )
  await page.goto('/tabula/calendar?month=2026-01')
})

test('сетка с понедельника и переходы к записям таблиц', async ({ page }) => {
  const days = page.locator('.cal-day')
  await expect(days).toHaveCount(35)
  await expect(days.first().locator('button')).toHaveAttribute(
    'aria-label',
    '29 декабря 2025',
  )
  const monday = days.nth(14)
  await expect(monday.locator('a')).toHaveCount(2)
  await expect(monday.locator('a').first()).toContainText('01:30')
  const stream = page.waitForRequest(
    (r) =>
      r.url().includes('/streams?') &&
      new URL(r.url()).searchParams.get('stream_id') === '75',
  )
  await monday.getByRole('link', { name: /Первый эфир/ }).click()
  await stream
  await expect(page.getByRole('heading', { name: 'Стримы' })).toBeVisible()
  await page.goBack()
  const release = page.waitForRequest(
    (r) =>
      r.url().includes('/releases?') &&
      new URL(r.url()).searchParams.get('game_id') === '84',
  )
  await monday.getByRole('link', { name: /Upcoming/ }).click()
  await release
  await expect(page.getByRole('heading', { name: 'Релизы' })).toBeVisible()
})

test('мобильный календарь и смена года', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 780 })
  await page.getByRole('button', { name: '12 января 2026' }).click()
  await expect(page.locator('.cal-detail a')).toHaveCount(2)
  await page.getByRole('button', { name: /Стримы/ }).click()
  await expect(page.locator('.cal-detail a')).toHaveCount(1)
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360)
  await page.getByRole('button', { name: 'Предыдущий месяц' }).click()
  await expect(page).toHaveURL(/month=2025-12/)
  await page.getByRole('button', { name: 'Следующий месяц' }).click()
  await expect(page).toHaveURL(/month=2026-01/)
})

test('праздники раскрываются и скрываются независимо от стримов и релизов', async ({
  page,
}) => {
  const badge = page.locator('.cal-entries .cal-holiday')
  await expect(badge).toContainText('+1')
  await badge.click()
  await expect(page.locator('.cal-detail .cal-holiday')).toHaveCount(2)
  await expect(page.getByText('Проверка календаря')).toBeVisible()
  const toggle = page.locator('.cal-filter[data-section="holidays"]')
  await toggle.click()
  await expect(toggle).toHaveAttribute('aria-pressed', 'false')
  await expect(page.locator('.cal-holiday')).toHaveCount(0)
  await expect(page.locator('.cal-detail a')).toHaveCount(2)
  await page.getByRole('button', { name: 'Следующий месяц' }).click()
  await expect(page).toHaveURL(/hide=holidays/)
  await page.getByRole('button', { name: 'Предыдущий месяц' }).click()
  await toggle.click()
  await expect(badge).toBeVisible()
})
