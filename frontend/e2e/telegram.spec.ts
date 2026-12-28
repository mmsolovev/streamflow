import { expect, test } from './fixtures.ts'

test('сверка сохраняет решение без повторной правки Telegram', async ({ page, api }) => {
  api.role = 'admin'
  const base = '/api/v1/admin/telegram/post-stream'
  const decisions: unknown[] = []
  const preview = { text: 'Заготовка', html: '', character_count: 9, character_limit: 4096 }
  await page.route('**' + base + '**', async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    if (path === base && request.method() === 'GET') {
      const run = {
        id: 10, announcement_id: 42, stream_id: '100', recordings: [],
        status: decisions.length ? 'edited' : 'needs_review',
        activity_since: decisions.length ? null : '2026-01-05T18:00:00',
        last_error: decisions.length ? null : 'Результат правки неизвестен',
      }
      return route.fulfill({
        json: {
          settings: { enabled: true, delay_seconds: 60, header: '', item: '', separator: '', footer: '', link_label: '' },
          runs: [run], target: run, announcements: [], announcements_total: 0, preview,
          operations: [{
            id: 77, job_id: run.id, status: run.status, kind: 'publish',
            before_text: 'Старый текст', after_text: 'Новый текст',
            before_urls: [], after_urls: ['https://example.invalid/videos/42'],
          }],
        },
      })
    }
    if (path === base + '/preview') return route.fulfill({ json: preview })
    if (path === base + '/review' && request.method() === 'POST') {
      decisions.push(request.postDataJSON())
      return route.fulfill({ json: { accepted: true, message: 'Решение сохранено' } })
    }
    return route.fallback()
  })
  await page.goto('/tabula/admin/telegram?tab=end')
  await expect(page.getByText('Нужна сверка', { exact: true })).toBeVisible()
  await expect(page.getByText(/В этом статусе с/)).toBeVisible()
  await expect(page.getByText('Старый текст')).toBeVisible()
  await expect(page.getByText('Новый текст')).toBeVisible()
  await expect(page.getByText('https://example.invalid/videos/42')).toBeVisible()
  for (const name of ['Проверить VOD', 'Опубликовать сейчас', 'Отменить правку', 'Вернуть оригинал']) {
    await expect(page.getByRole('button', { name, exact: true })).toBeDisabled()
  }
  await page.getByRole('button', { name: 'Правка применена', exact: true }).click()
  expect(decisions).toEqual([])
  await page.getByRole('button', { name: 'Сохранить сверку' }).click()
  await expect(page.getByText('Отредактирован', { exact: true })).toBeVisible()
  expect(decisions).toEqual([{ run_id: 10, operation_id: 77, outcome: 'applied' }])
})


test('минута ожидания, смена статуса и черновик редактора', async ({ page, api }) => {
  api.role = 'admin'
  const base = '/api/v1/admin/telegram/post-stream'
  const preview = { text: 'Исходный текст', html: '', character_count: 14, character_limit: 4096 }
  const responses: number[] = []
  let full = 0, probes = 0, previews = 0
  let revision = 1
  await page.clock.install()
  await page.route('**' + base + '**', async (route) => {
    const req = route.request()
    const url = new URL(req.url())
    const version = String(revision).padStart(24, '0')
    if (req.method() === 'POST' && url.pathname === base + '/preview') {
      previews++
      return route.fulfill({ json: { ...preview, text: req.postDataJSON().item + ' v' + revision } })
    }
    if (req.method() !== 'GET') return route.fallback()
    if (url.pathname === base + '/version') {
      probes++
      responses.push(Buffer.byteLength(JSON.stringify({ version })))
      return route.fulfill({ json: { version } })
    }
    if (url.pathname !== base) return route.fallback()
    full++
    const run = { id: 10, stream_id: '100', recordings: [], status: revision < 3 ? 'waiting' : 'edited' }
    const state = {
      version, target: run, runs: [run], operations: [], preview,
      settings: { enabled: true, delay_seconds: 60, header: '', item: '{{link}}',
        separator: '', footer: '', link_label: revision === 3 ? 'Изменено' : 'VOD' },
      announcements: [], announcements_total: 0, announcements_limit: 50,
    }
    responses.push(Buffer.byteLength(JSON.stringify(state)))
    return route.fulfill({ json: state })
  })
  await page.goto('/tabula/admin/telegram?tab=end')
  await expect(page.getByText('Ждёт VOD', { exact: true })).toBeVisible()
  for (let i = 1; i <= 12; i++) {
    const response = page.waitForResponse(r => r.url().includes(base + '/version'))
    await page.clock.fastForward(5000)
    await response
    await expect.poll(() => probes).toBe(i)
  }
  expect({ full, previews, probes }).toEqual({ full: 1, previews: 0, probes: 12 })
  expect(responses.slice(1).reduce((sum, n) => sum + n, 0)).toBe(456)
  const field = page.locator('textarea[rows="3"]').last()
  await field.fill('Черновик {{link}}')
  await expect(page.getByText('Черновик {{link}} v1')).toBeVisible()
  revision = 2
  await page.clock.fastForward(5000)
  await expect(page.getByText('Черновик {{link}} v2')).toBeVisible()
  expect(full).toBe(2)
  revision = 3
  await page.clock.fastForward(5000)
  await expect(page.getByText('Отредактирован', { exact: true })).toBeVisible()
  await expect(field).toHaveValue('Черновик {{link}}')
  await expect(page.getByRole('button', { name: 'Сохранить', exact: true })).toBeDisabled()
  await page.getByRole('button', { name: 'Загрузить новые настройки' }).click()
  await expect(field).toHaveValue('{{link}}')
  await expect(page.getByText('Исходный текст')).toBeVisible()
  await page.clock.fastForward(15000)
  expect({ full, probes }).toEqual({ full: 3, probes: 14 })
  const search = page.getByPlaceholder('Поиск постов')
  await search.pressSequentially('тест')
  await expect.poll(() => full).toBe(4)
})
