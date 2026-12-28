import { expect, test } from './fixtures.ts'
import type { components } from '../src/api/schema.d.ts'

type AdminUser = components['schemas']['AdminUserView']
type AdminRole = components['schemas']['Role']

test('администратор видит права и меняет роль после подтверждения', async ({ page, api }) => {
  api.role = 'admin'
  const roles: components['schemas']['AdminRoleView'][] = [
    { role: 'owner', capabilities: ['recommend', 'edit_tables', 'admin_commands', 'manage_editors', 'host_lotto', 'manage_staff', 'manage_service_ban'] },
    { role: 'streamer', capabilities: ['recommend', 'edit_tables', 'admin_commands', 'manage_editors', 'host_lotto'] },
    { role: 'admin', capabilities: ['recommend', 'edit_tables', 'admin_commands', 'manage_editors'] },
    { role: 'editor', capabilities: ['recommend', 'edit_tables'] },
    { role: 'user', capabilities: ['recommend'] },
  ]
  const owner: AdminUser = {
    id: 1, login: 'owner', display_name: 'Владелец канала', role: 'owner',
    display_role: 'admin', assignable_roles: [],
    is_twitch_banned: false, is_service_banned: false, restrictions: [],
  }
  let viewer: AdminUser = {
    id: 2, login: 'viewer', display_name: 'Зритель', role: 'user',
    display_role: 'user', assignable_roles: ['editor'],
    is_twitch_banned: false, is_service_banned: false, restrictions: [],
  }
  const writes: unknown[] = []
  await page.route('**/api/v1/admin/roles', (route) => route.fulfill({ json: roles }))
  await page.route(/\/api\/v1\/admin\/users\?/, (route) => {
    const params = new URL(route.request().url()).searchParams
    const q = params.get('q') ?? ''
    const role = params.get('role')
    const items = [owner, viewer].filter((user) =>
      (!role || user.role === role) && (user.login?.includes(q) ?? false),
    )
    return route.fulfill({ json: { items, total: items.length, limit: 25, offset: 0 } })
  })
  await page.route('**/api/v1/admin/users/2/role', (route) => {
    const body = route.request().postDataJSON() as { role: AdminRole }
    writes.push(body)
    viewer = { ...viewer, role: body.role, display_role: body.role, assignable_roles: ['user'] }
    return route.fulfill({ json: viewer })
  })

  await page.goto('/tabula/admin/management')
  const matrix = page.getByRole('region', { name: 'Роли и доступ' })
  await expect(matrix.getByRole('columnheader')).toHaveText([
    'Возможность', 'Владелец', 'Стример', 'Администратор', 'Редактор', 'Пользователь',
  ])
  await expect(matrix.getByRole('row', { name: /Проводить лотерею/ }).getByRole('cell')).toHaveText([
    'Доступно', 'Доступно', 'Недоступно', 'Недоступно', 'Недоступно',
  ])
  const users = page.getByRole('region', { name: 'Пользователи' })
  await expect(users.getByRole('row', { name: /Владелец канала/ })).toContainText('Недоступно')

  await users.getByPlaceholder('Имя, логин или ID Twitch').fill('@view')
  await expect(users.getByRole('row', { name: /Владелец канала/ })).toHaveCount(0)
  const change = users.getByRole('combobox', { name: 'Изменить роль: Зритель' })
  await expect(change.getByRole('option')).toHaveText(['Выбрать роль', 'Редактор'])
  await change.selectOption('editor')
  await page.getByRole('dialog').getByRole('button', { name: 'Отмена' }).click()
  expect(writes).toEqual([])

  await change.selectOption('editor')
  await page.getByRole('dialog').getByRole('button', { name: 'Изменить роль' }).click()
  await expect(users.getByRole('row', { name: /Зритель/ }).getByRole('cell').nth(1)).toHaveText('Редактор')
  expect(writes).toEqual([{ role: 'editor', expected_role: 'user' }])

  const filter = users.getByRole('combobox', { name: 'Фильтр по роли' })
  await filter.selectOption('admin')
  await expect(users.getByText('Пользователи не найдены.')).toBeVisible()
  await filter.selectOption('editor')
  await expect(users.getByRole('row', { name: /Зритель/ })).toBeVisible()

  await page.setViewportSize({ width: 390, height: 840 })
  await expect(matrix.locator('summary').filter({ hasText: 'Редактор' })).toBeVisible()
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})
