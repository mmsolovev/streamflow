import { expect, test } from './fixtures.ts'

test('Оформление никнеймов переключается и запоминается', async ({ page, api }) => {
  api.role = 'user'
  let calls = 0
  await page.route('**/api/v1/users/styles?*', (route) => {
    const keys = new URL(route.request().url()).searchParams.getAll('keys')
    if (keys.includes('tester')) calls++
    return route.fulfill({
      json: {
        tester: {
          color: '#55ff99',
          paint: { background: 'linear-gradient(90deg,red,blue)', shadow: '' },
          pending: false,
        },
      },
    })
  })
  await page.goto('/tabula/games')
  const user = page.getByRole('button', { name: 'Tester', exact: true })
  await expect(user.locator('.nickname-paint')).toBeVisible()
  await user.click()
  const mode = page.getByLabel('Оформление никнеймов')
  await mode.selectOption('twitch')
  await expect(user.locator('.nickname')).toHaveCSS('color', 'rgb(85, 255, 153)')
  await mode.selectOption('off')
  await expect(user.locator('.nickname')).toHaveCount(0)
  await page.reload()
  await user.click()
  await expect(mode).toHaveValue('off')
  expect(calls).toBe(1)
})
