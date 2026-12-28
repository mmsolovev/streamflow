import { expect, test } from './fixtures.ts'

test('редактор сбрасывает исключение и добавляет тег стрима', async ({ page, api }) => {
  api.role = 'editor'
  const writes: unknown[] = []
  await page.route('**/api/v1/meta/stream-tags', (route) => route.fulfill({ json: { items: [] } }))
  await page.route('**/api/v1/streams/75/tags', async (route) => {
    if (route.request().method() === 'PATCH') writes.push(route.request().postDataJSON())
    return route.fulfill({ json: {
      stream_id: 75, stream_title: 'Первый эфир', tags: ['Action'],
      overrides: [{ name: 'Кооп', decision: 'exclude' }],
    } })
  })
  await page.goto('/tabula/streams')
  await page.getByRole('button', { name: 'Редактировать', exact: true }).click()
  await page.getByRole('button', { name: 'Редактировать теги: Первый эфир' }).click()
  await page.getByRole('checkbox', { name: /Кооп/ }).check()
  await page.getByPlaceholder('Свой тег').fill('Марафон')
  await page.getByRole('button', { name: 'Добавить свой тег' }).click()
  expect(writes).toEqual([])
  await page.getByRole('button', { name: 'Сохранить', exact: true }).click()
  await expect(page.getByText('Теги стрима сохранены.')).toBeVisible()
  expect(writes).toEqual([{ tags: ['Action', 'Марафон'], expected_tags: ['Action'], reset_tags: ['Кооп'] }])
})
