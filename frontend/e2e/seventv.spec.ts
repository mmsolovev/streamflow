import { expect, test } from './fixtures.ts'

test('7TV сравнивает псевдонимы и ищет по тегу без записи', async ({ page, api }) => {
  api.role = 'admin'
  const id = '61e4710877175547b4258856'
  const activeId = '000000000000000000000001'
  const winter = '000000000000000000000002'
  const item = (alias: string) => ({
    id,
    alias,
    defaultName: 'catJam',
    tags: [],
    preview: '🐱',
  })
  await page.route('**/api/v1/7tv/**', (route) => {
    const url = new URL(route.request().url())
    expect(route.request().method()).toBe('GET')
    if (url.pathname.endsWith('/popularity')) {
      if (url.searchParams.has('start')) {
        expect(new Date(url.searchParams.get('start')!).getDate()).toBe(1)
        expect(new Date(url.searchParams.get('end')!).getDate()).toBe(16)
        return route.fulfill({
          json: { counts: { [id]: 3, otherCat: 11, snow: 5 }, partial: true },
        })
      }
      expect(url.searchParams.get('days')).toBe('7')
      if (url.searchParams.get('set_id') === winter)
        return route.fulfill({ json: { counts: { snow: 15 }, partial: false } })
      return route.fulfill({ json: { counts: { pog: 12 }, partial: false } })
    }
    if (url.pathname.endsWith('/history')) {
      const search = url.searchParams.get('query')
      const change = {
        id: '1',
        set_id: winter,
        emote_id: id,
        created_at: '2026-01-01T00:00:00',
        kind: 'remove',
        old_alias: null,
        alias: null,
      }
      const items =
        search === 'oldcat'
          ? [
              change,
              {
                ...change,
                id: '2',
                kind: 'rename',
                old_alias: 'OldCat',
                alias: 'NewCat',
              },
            ]
          : [change]
      return route.fulfill({
        json: {
          items,
          total: items.length,
          has_more: false,
          synced_at: '2026-01-01T00:00:00',
          failed: false,
        },
      })
    }
    if (url.pathname.endsWith('/sets'))
      return route.fulfill({
        json: [
          { id: activeId, name: 'Active', owner: 'channel', count: 1 },
          { id: winter, name: 'Winter', owner: 'channel', count: 2 },
        ],
      })
    if (url.pathname.endsWith('/status'))
      return route.fulfill({
        json: { enabled: false, pool_size: 10, pool_active: 0, reward_cost: 100 },
      })
    if (url.pathname.endsWith('/search')) {
      expect(url.searchParams.get('tag')).toBe('christmas')
      expect(url.searchParams.get('query')).toBe('catJam')
      return route.fulfill({
        json: {
          items: [{ ...item('SantaCatJam'), id: 'other' }],
          pageCount: 1,
          totalCount: 1,
        },
      })
    }
    const other = url.searchParams.get('set_id')
    return route.fulfill({
      json: {
        id: other ?? activeId,
        name: other === winter ? 'Winter' : other ? 'Linked' : 'Active',
        capacity: 100,
        items: other
          ? [
              { ...item('CatJam'), id: 'otherCat' },
              { ...item('Snow'), id: 'snow' },
            ]
          : [item('catJam'), { ...item('Pog'), id: 'pog' }],
      },
    })
  })
  await page.goto('/tabula/admin/7tv')
  await expect(page.getByRole('link', { name: 'catJam', exact: true })).toHaveAttribute(
    'href',
    'https://7tv.app/emotes/' + id,
  )
  const sort = page.getByLabel('Сортировка смайликов')
  await sort.selectOption('7')
  const counts = page.getByText(/^В чате ·/)
  await expect(counts).toHaveText(['В чате · 12', 'В чате · 0'])
  await page.getByText(/Сначала частые/).click()
  await expect(counts).toHaveText(['В чате · 0', 'В чате · 12'])
  await sort.selectOption('0')
  await expect(counts).toHaveCount(0)
  await page.getByText('Сравнение', { exact: true }).click()
  const select = page.getByLabel('Наборы стримера 7TV')
  await expect(select.locator('option', { hasText: 'активный' })).toBeDisabled()
  await select.selectOption(winter)
  await expect(page.getByRole('link', { name: /Winter/ })).toBeVisible()
  await expect(page.getByText('В чате · 15', { exact: true })).toBeVisible()
  await sort.selectOption('custom')
  await page.getByLabel('Начало периода').fill('2025-01-01')
  await page.getByLabel('Конец периода').fill('2025-02-15')
  await page.getByRole('button', { name: 'Применить' }).click()
  await expect(page.getByText('В чате · 5', { exact: true })).toBeVisible()
  await page.getByLabel('Второй набор').fill('https://7tv.app/emote-sets/' + id)
  await page.getByRole('button', { name: 'Сравнить' }).click()
  await expect(page.getByRole('link', { name: /Linked/ })).toBeVisible()
  await page.getByRole('button', { name: 'Регистр 1' }).click()
  await expect(counts).toHaveText(['В чате · 3', 'В чате · 11'])
  await expect(page.getByText(/История неполная/)).toBeVisible()
  await page.getByText('История', { exact: true }).click()
  await page.getByLabel('Поиск по истории').fill('oldcat')
  await expect(page.getByText('Найдено событий: 2')).toBeVisible()
  await expect(page.getByText('OldCat → NewCat')).toBeVisible()
  await expect(page.getByText('Удалён', { exact: true })).toBeVisible()
  await page.getByText('Сравнение', { exact: true }).click()
  await expect(page.getByText('Snow')).toHaveCount(0)
  await expect(page.getByTitle('Скопировать CatJam', { exact: true })).toBeVisible()
  await page.getByText('Активный набор', { exact: true }).click()
  await sort.selectOption('0')
  await page.getByText('Аналоги', { exact: true }).first().click()
  await expect(page.getByText('≈ catJam')).toBeVisible()
  await page.getByRole('button', { name: /Смайлики за баллы/ }).click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

test('7TV автоматически подгружает события архива при прокрутке', async ({
  page,
  api,
}) => {
  api.role = 'admin'
  await page.route('**/api/v1/7tv/**', (route) => {
    const url = new URL(route.request().url())
    if (url.pathname.endsWith('/history')) {
      const first = url.searchParams.get('page') === '1'
      const items = Array.from({ length: first ? 50 : 1 }, (_, i) => ({
        id: first ? String(i) : '50',
        set_id: 'winter',
        emote_id: 'cat',
        created_at: '2026-01-01T00:00:00',
        kind: 'add',
        old_alias: null,
        alias: first ? 'Cat' + i : 'EarliestCat',
      }))
      return route.fulfill({
        json: {
          items,
          total: 51,
          has_more: first,
          synced_at: '2026-01-01T00:00:00',
          failed: false,
        },
      })
    }
    if (url.pathname.endsWith('/sets')) return route.fulfill({ json: [] })
    if (url.pathname.endsWith('/status'))
      return route.fulfill({ json: { enabled: false } })
    return route.fulfill({ json: { id: 'winter', name: 'Winter', items: [] } })
  })
  await page.goto('/tabula/admin/7tv')
  await page.getByText('История', { exact: true }).click()
  await page.getByText('Cat49', { exact: true }).scrollIntoViewIfNeeded()
  await expect(page.getByText('EarliestCat', { exact: true })).toBeVisible()
})
