import { expect, test } from './fixtures.ts'

test('закладка с длинным адресом советов ведёт на короткий', async ({ page }) => {
  await page.goto('/tabula/recommendations?search=Inside#saved')
  await expect(page).toHaveURL('/tabula/recs?search=Inside#saved')
  await expect(page.getByRole('heading', { name: 'Советы', exact: true })).toBeVisible()
})

test('старый адрес сохраняет параметры и якорь на странице канала', async ({ page }) => {
  await page.goto('/media/clips?period=month#selection')
  await expect(page).toHaveURL('/tabula/clips?period=month#selection')
  await expect(page.getByRole('heading', { name: 'Клипы', exact: true })).toBeVisible()
})

test('публичный маршрут и меню используют адреса Tabula без групп', async ({ page }) => {
  await page.goto('/tabula')
  await expect(page).toHaveURL('/tabula/streams')
  await expect(page.getByRole('link', { name: 'Медиа', exact: true })).toHaveAttribute('href', '/tabula/recordings')
  await expect(page.getByRole('link', { name: 'Бот', exact: true })).toHaveAttribute('href', '/tabula/commands')
})

test('административный адрес из старой ссылки остаётся защищён', async ({ page, api }) => {
  api.role = 'user'
  await page.goto('/bot/vip')
  await expect(page).toHaveURL('/tabula/admin/vip')
  await expect(page.getByRole('heading', { name: 'Доступ закрыт' })).toBeVisible()
})
