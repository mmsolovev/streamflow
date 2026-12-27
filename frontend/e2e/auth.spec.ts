import { expect, test } from './fixtures.ts'

test('вход требует согласия, возврат очищает URL, выход завершает сессию', async ({
  page,
  api,
}) => {
  await page.route('/api/v1/auth/login', (route) => {
    expect(route.request().method()).toBe('GET')
    api.role = 'user'
    return route.fulfill({ status: 302, headers: { location: '/games?login=success' } })
  })
  await page.route('/api/v1/auth/logout', (route) => {
    expect(route.request().method()).toBe('POST')
    api.role = 'guest'
    return route.fulfill({ status: 204 })
  })
  await page.goto('/games')
  const login = page.getByRole('button', { name: 'Войти через Twitch' })
  await login.click()
  const confirm = page.getByRole('button', { name: 'Войти', exact: true })
  await expect(confirm).toBeDisabled()
  await page.getByRole('checkbox', { name: /Я согласен/ }).check()
  await confirm.click()
  await page.getByRole('button', { name: 'Tester' }).click()
  await expect(page).toHaveURL('/games')
  await page.getByRole('button', { name: 'Выйти' }).click()
  await expect(login).toBeVisible()
  expect(api.role).toBe('guest')
})

test('гость видит приглашение войти вместо формы и редактирования', async ({ page }) => {
  await page.goto('/recommendations')
  await expect(page.getByRole('button', { name: 'Войти через Twitch' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Редактировать' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Предложить игру' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('button', { name: 'Войти через Twitch' })).toBeDisabled()
  await expect(dialog.getByPlaceholder('Название игры…')).toHaveCount(0)
})

for (const role of ['user', 'editor', 'admin'] as const) {
  test(
    role + ' — права на чужую рекомендацию и выбор пользователя',
    async ({ page, api }) => {
      api.role = role
      await page.goto('/recommendations')
      await page.getByRole('button', { name: 'Редактировать' }).click()
      await expect(page.locator('[data-row-key]:visible')).toContainText('Inside')
      const remove = page
        .locator('[data-row-key]:visible')
        .getByTitle(/Удалить рекомендацию:/)
      if (role !== 'user') await expect(remove).toBeVisible()
      else await expect(remove).toHaveCount(0)
      await page.getByRole('button', { name: 'Предложить игру' }).click()
      const login = page.getByPlaceholder('Никнейм пользователя')
      await expect(login).toHaveValue('Tester')
      await expect(login).toBeEditable({ editable: role !== 'user' })
    },
  )
}

test('редактор отправляет логин выбранного автора, даже если отображаемое имя другое', async ({
  page,
  api,
}) => {
  api.role = 'editor'
  await page.route('/api/v1/recommendations', (route) => {
    if (route.request().method() !== 'POST') return route.fallback()
    expect(route.request().postDataJSON()).toMatchObject({
      query: 'Inside',
      user_login: 'target',
    })
    return route.fulfill({
      json: { outcome: 'voted', message: 'Добавлено', target_list: 'recommendations' },
    })
  })
  await page.goto('/recommendations')
  await page.getByRole('button', { name: 'Редактировать' }).waitFor()
  await page.getByRole('button', { name: 'Предложить игру' }).click()
  await page.getByPlaceholder('Никнейм пользователя').fill('tar')
  await page.getByRole('button', { name: 'Другой зритель' }).click()
  await page.getByPlaceholder('Название игры…').fill('Inside')
  await page.getByRole('button', { name: 'Предложить', exact: true }).click()
  await expect(page.getByRole('dialog')).toContainText('Игра «Inside» добавлена')
})
