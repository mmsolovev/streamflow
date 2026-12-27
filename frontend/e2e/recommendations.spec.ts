import type { Page } from '@playwright/test'
import { expect, test, recommendation } from './fixtures.ts'

async function submit(page: Page, selectCandidate = false) {
  await page.goto('/recommendations')
  await page.getByRole('button', { name: 'Редактировать' }).waitFor()
  await page.getByRole('button', { name: 'Предложить игру' }).click()
  const title = page.getByPlaceholder('Название игры…')
  const note = page.getByPlaceholder('Почему стоит посмотреть?')
  await title.fill('Celeste')
  if (selectCandidate) {
    await page.getByRole('button', { name: /Celeste.*2018/ }).click()
  }
  await note.fill('Отличный платформер')
  await page.getByRole('button', { name: 'Предложить', exact: true }).click()
  return { title, note }
}

test.beforeEach(({ api }) => {
  api.role = 'user'
})

test('свой совет появляется в списке и удаляется после подтверждения', async ({
  page,
  api,
}) => {
  const item = recommendation(85, 'Celeste', 'tester')
  await page.route('/api/v1/recommendations', (route) => {
    const request = route.request()
    if (request.method() !== 'POST') return route.fallback()
    expect(request.postDataJSON()).toEqual({
      query: 'Celeste',
      note: 'Отличный платформер',
      user_login: null,
      igdb_id: '991',
    })
    api.recommendations.push(item)
    return route.fulfill({
      json: {
        outcome: 'created',
        message: 'Добавлено',
        recommendation: item,
        target_list: 'recommendations',
      },
    })
  })
  await page.route('/api/v1/recommendations/85?user_login=tester', (route) => {
    expect(route.request().method()).toBe('DELETE')
    api.recommendations = api.recommendations.filter((row) => row.id !== 85)
    return route.fulfill({
      json: { outcome: 'deleted', message: 'Рекомендация удалена.' },
    })
  })
  await submit(page, true)
  await expect(page.getByRole('dialog')).toContainText('Игра «Celeste» добавлена')
  await page.getByRole('button', { name: 'ОК', exact: true }).click()
  const rows = page.locator('[data-row-key]:visible')
  await expect(rows).toHaveCount(2)
  await page.getByRole('button', { name: 'Редактировать' }).click()
  await rows
    .filter({ hasText: 'Celeste' })
    .getByTitle(/Удалить рекомендацию:/)
    .click()
  await expect(page.getByText(/Удалить рекомендацию «Celeste»/)).toBeVisible()
  expect(api.recommendations).toHaveLength(2)
  await page.getByRole('button', { name: 'Удалить', exact: true }).click()
  await expect(rows).toHaveCount(1)
  await expect(rows).toContainText('Inside')
})

test('повторный голос с HTTP 200 не показывает успешное добавление', async ({
  page,
  api,
}) => {
  api.recommendations.push(recommendation(85, 'Celeste', 'tester'))
  const message = 'Уже рекомендована «Celeste».'
  await page.route('/api/v1/recommendations', (route) =>
    route.fulfill({
      json: {
        outcome: 'duplicate_vote',
        message,
        recommendation: null,
        target_list: null,
      },
    }),
  )
  const { title } = await submit(page)
  await expect(page.getByText(message)).toBeVisible()
  await expect(title).toHaveValue('Celeste')
  await expect(page.getByText(/Игра «Celeste» добавлена/)).toHaveCount(0)
})

for (const [status, message] of [
  [403, 'Нет прав на добавление'],
  [503, 'Сервис временно недоступен'],
] as const) {
  test('отказ API ' + status + ' сохраняет игру и комментарий', async ({ page }) => {
    await page.route('/api/v1/recommendations', (route) =>
      route.fulfill({ status, json: { detail: { code: 'rejected', message } } }),
    )
    const { title, note } = await submit(page)
    await expect(page.getByText(message)).toBeVisible()
    await expect(title).toHaveValue('Celeste')
    await expect(note).toHaveValue('Отличный платформер')
    await expect(
      page.getByRole('button', { name: 'Предложить', exact: true }),
    ).toBeEnabled()
  })
}

test('401 при записи сбрасывает истёкшую сессию без перезагрузки', async ({
  page,
  api,
}) => {
  await page.route('/api/v1/recommendations', (route) => {
    api.role = 'guest'
    return route.fulfill({
      status: 401,
      json: { detail: { code: 'unauthorized', message: 'Сессия истекла' } },
    })
  })
  await submit(page)
  await expect(
    page.getByRole('dialog').getByRole('button', { name: 'Войти через Twitch' }),
  ).toBeVisible()
  await expect(page.getByRole('button', { name: 'Редактировать' })).toHaveCount(0)
})

test('поиск ждёт окончания ввода и позволяет повторить запрос после 429', async ({ page }) => {
  const queries: string[] = []
  await page.route('**/api/v1/recommendations/search?**', (route) => {
    queries.push(new URL(route.request().url()).searchParams.get('query') ?? '')
    if (queries.length > 1) return route.fallback()
    return route.fulfill({
      status: 429,
      json: { detail: { code: 'igdb_busy', message: 'Поиск игр занят.' } },
    })
  })
  await page.goto('/recommendations')
  await page.getByRole('button', { name: 'Предложить игру' }).click()
  const title = page.getByPlaceholder('Название игры…')
  await title.pressSequentially('Celeste')
  await expect(page.getByRole('alert')).toContainText('Поиск игр занят.')
  expect(queries).toEqual(['Celeste'])
  await page.getByRole('button', { name: 'Повторить поиск' }).click()
  await expect(page.getByRole('button', { name: /Celeste.*2018/ })).toBeVisible()
  expect(queries).toEqual(['Celeste', 'Celeste'])
  await expect(title).toHaveValue('Celeste')
})
