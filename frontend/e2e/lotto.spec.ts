import { expect, test } from './fixtures.ts'

const endpoint = '**/api/v1/interactive/lotto'
const ticket = {
  id: 1,
  name: 'Viewer',
  numbers: [21, 3, 42, 18, 88, 7, 4, 97],
  won: false,
  winning_cells: [],
}

test('ведущий проводит раунд и выбирает длительность VIP', async ({ page }) => {
  await page.route('**/api/v1/auth/me', (route) =>
    route.fulfill({
      json: {
        id: 7,
        login: 'tester',
        display_name: 'Tester',
        role: 'owner',
        capabilities: ['host_lotto'],
        can_write: true,
      },
    }),
  )
  let status = 'idle'
  const draws: number[] = []
  let prize: { ticket_id: number; days: number } | undefined
  const decisions: unknown[] = []
  await page.route(endpoint + '**', (route) => {
    if (route.request().method() === 'POST') {
      const body = route.request().postDataJSON()
      if (body.action === 'open') status = 'open'
      if (body.action === 'start') status = 'playing'
      if (body.action === 'draw') {
        draws.push(ticket.numbers[draws.length])
        if (draws.length === 4) status = 'finished'
      }
      if (route.request().url().endsWith('/vip/decision')) decisions.push(body)
      else if (body.ticket_id) prize = body
    }
    const won = status === 'finished'
    return route.fulfill({
      json: {
        status,
        draws,
        round_id: status === 'idle' ? null : 5,
        tickets:
          status === 'idle'
            ? []
            : [{ ...ticket, won, winning_cells: won ? [0, 1, 2, 3] : [] }],
        history: won
          ? [
              {
                id: 1,
                name: 'Viewer',
                round_id: 5,
                finished_at: '2026-12-26T12:00:00',
                vip_until: prize ? '2027-01-05T12:00:00' : null,
                vip_status: prize
                  ? ['review', 'active', 'manual'][decisions.length]
                  : null,
                vip_revision: 3 + decisions.length,
              },
            ]
          : [],
      },
    })
  })
  await page.goto('/interactive')
  await page.getByRole('button', { name: 'Открыть регистрацию' }).click()
  await expect(page.locator('.lot-ticket li')).toHaveCount(8)
  await page.getByRole('button', { name: 'Начать' }).click()
  for (let i = 1; i <= 4; i++) {
    await page.getByRole('button', { name: 'Следующее число' }).click()
    await expect(page.locator('.lot-chip')).toHaveCount(i)
  }
  await expect(page.getByText('Победитель — Viewer')).toBeVisible()
  await expect(page.locator('.lot-line')).toHaveCount(4)
  await page.getByRole('spinbutton').fill('10')
  page.once('dialog', (dialog) => dialog.accept())
  await page.getByRole('button', { name: 'Выдать VIP' }).click()
  await expect(page.getByText(/VIP на сверке/)).toBeVisible()
  expect(prize).toEqual({ ticket_id: 1, days: 10 })
  page.once('dialog', (dialog) => dialog.dismiss())
  await page.getByRole('button', { name: 'Подтвердить приз' }).click()
  expect(decisions).toHaveLength(0)
  page.once('dialog', (dialog) => dialog.accept())
  await page.getByRole('button', { name: 'Подтвердить приз' }).click()
  await expect(page.getByText(/VIP до/)).toBeVisible()
  page.once('dialog', (dialog) => dialog.accept())
  await page.getByRole('button', { name: 'Управлять вручную' }).click()
  await expect(page.getByText('VIP под ручным управлением')).toBeVisible()
  expect(decisions).toEqual([
    { ticket_id: 1, revision: 3, decision: 'confirm' },
    { ticket_id: 1, revision: 4, decision: 'manual' },
  ])
})

test('зритель видит билет без управления на узком экране', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 780 })
  await page.route(endpoint, (route) =>
    route.fulfill({
      json: { round_id: 1, status: 'open', tickets: [ticket], draws: [], history: [] },
    }),
  )
  await page.goto('/interactive/lotto')
  await expect(page.getByText('Viewer')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Начать' })).toHaveCount(0)
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360)
})

test('повторная проверка сохраняет билеты, история загружается по запросу', async ({
  page,
}) => {
  const winner = (id: number) => ({
    id,
    round_id: id,
    name: 'Winner' + id,
    finished_at: '2026-12-26T12:00:00',
    vip_status: null,
    vip_revision: 0,
    vip_until: null,
  })
  let checks = 0
  let pages = 0
  await page.route(endpoint, (route) => {
    if (route.request().headers()['if-none-match'] === 'W/"test"') {
      checks++
      return route.fulfill({ status: 304, headers: { ETag: 'W/"test"' } })
    }
    return route.fulfill({
      headers: { ETag: 'W/"test"' },
      json: {
        round_id: 3,
        status: 'open',
        tickets: [ticket],
        draws: [],
        history: [winner(2)],
        next_before: 2,
      },
    })
  })
  await page.route(endpoint + '/history?before=2', (route) => {
    pages++
    return route.fulfill({ json: { history: [winner(1)], next_before: null } })
  })
  await page.goto('/interactive/lotto')
  await expect(page.getByText('Winner2')).toBeVisible()
  await expect.poll(() => checks).toBeGreaterThan(0)
  await expect(page.getByText('Viewer')).toBeVisible()
  expect(pages).toBe(0)
  await page.getByRole('button', { name: 'Старее' }).click()
  await expect(page.getByText('Winner1')).toBeVisible()
  await page.getByRole('button', { name: 'Новее' }).click()
  await expect(page.getByText('Winner2')).toBeVisible()
})
