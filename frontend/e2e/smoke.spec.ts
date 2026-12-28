import { expect, test, games } from './fixtures.ts'

test('вне Sandbox страница /dev отсутствует', async ({ page }) => {
  const calls: string[] = []
  page.on('request', request => {
    if (new URL(request.url()).pathname.startsWith('/api/sandbox')) calls.push(request.url())
  })
  await page.goto('/dev')
  await expect(page.getByRole('heading', { name: '404' })).toBeVisible()
  await expect(page.locator('.sc-home, .sd')).toHaveCount(0)
  expect(calls).toEqual([])
})

const SECTIONS = [
  { path: '/tabula/games', title: 'Игры' },
  { path: '/tabula/streams', title: 'Стримы' },
  { path: '/tabula/releases', title: 'Релизы' },
  { path: '/tabula/recs', title: 'Советы' },
  { path: '/tabula/hltb', title: 'HowLongToBeat' },
]

/** Видимые строки списка (на узких экранах это карточки, на широких — таблица). */
const visibleRows = (page: import('@playwright/test').Page) =>
  page.locator('[data-row-key]:visible')

test.describe('разделы «Статистики»', () => {
  for (const section of SECTIONS) {
    test(`${section.path}: открывается без ошибок и показывает строки`, async ({
      page,
    }) => {
      await page.goto(section.path)

      await expect(
        page.getByRole('heading', { name: section.title, level: 1 }),
      ).toBeVisible()
      await expect(visibleRows(page).first()).toBeVisible()
    })
  }
})

test('в строке LIVE участники без @ отсортированы по длине отображаемого имени', async ({ page }) => {
  await page.route('**/api/v1/streams/current', (route) =>
    route.fulfill({
      json: {
        id: 76,
        started_at: '2026-01-12T19:00:00',
        title: 'Кооп @hyver @new_guest @ww @long_login',
        games: [],
        duration_minutes: 20,
        channel_url: 'https://www.twitch.tv/demo',
        mentioned_logins: ['hyver', 'new_guest', 'ww', 'long_login'],
        mentioned_display_names: { hyver: 'HYVER', ww: 'WWWWWWWWWWWWWWWWWW', long_login: 'A' },
      },
    }),
  )
  await page.goto('/tabula/streams')

  const row = visibleRows(page).filter({ hasText: 'LIVE' })
  await expect(row.getByRole('link', { name: 'HYVER', exact: true })).toHaveAttribute(
    'href',
    'https://www.twitch.tv/hyver',
  )
  await expect(row.getByRole('link', { name: 'new_guest', exact: true })).toBeVisible()
  await expect(row.getByRole('link', { name: /^@/ })).toHaveCount(0)
  const links = row.getByRole('link', { name: /^(A|HYVER|new_guest|W+)$/ })
  await expect(links).toHaveText(['A', 'HYVER', 'new_guest', 'WWWWWWWWWWWWWWWWWW'])
  const tops = await links.evaluateAll((chips) => chips.map((chip) => chip.getBoundingClientRect().top))
  expect(tops[1]).toBe(tops[0])
  expect(tops[3]).toBeGreaterThan(tops[0])
})

test('в архивном стриме участники заполняют строку и переносятся целиком', async ({ page }) => {
  const longest = 'WWWWWWWWWWWWWWWWWW'
  await page.route(/\/api\/v1\/streams\?/, (route) =>
    route.fulfill({
      json: {
        items: [
          {
            id: 75,
            started_at: '2026-01-12T16:00:00',
            ended_at: '2026-01-12T18:00:00',
            title: 'Первый эфир',
            games: [],
            tags: [],
            participants: [
              { user_id: 1, login: 'long_name', display_name: longest },
              { user_id: 2, login: 'bb', display_name: 'BB' },
              { user_id: 3, login: 'a', display_name: 'A' },
            ],
            vod_url: null,
            vod_urls: [],
          },
        ],
        total: 1,
        total_all: 1,
        aggregates: {},
        limit: 24,
        offset: 0,
      },
    }),
  )
  await page.goto('/tabula/streams')

  const row = visibleRows(page).filter({ hasText: 'Первый эфир' })
  const labels = row.getByRole('button', { name: /^(A|BB|W+)$/ })
  await expect(labels).toHaveText(['A', 'BB', longest])
  const boxes = await labels.evaluateAll((buttons) =>
    buttons.map((button) => {
      const chip = button.parentElement!.getBoundingClientRect()
      const cell = button.closest('[role="cell"]')!.getBoundingClientRect()
      return { top: chip.top, left: chip.left, right: chip.right, cellRight: cell.right }
    }),
  )
  expect(boxes[1].top).toBe(boxes[0].top)
  expect(boxes[1].left).toBeGreaterThan(boxes[0].left)
  expect(boxes[2].top).toBeGreaterThan(boxes[0].top)
  expect(boxes[2].left).toBe(boxes[0].left)
  expect(boxes[2].right).toBeLessThanOrEqual(boxes[2].cellRight)
})

test.describe('фильтры', () => {
  test('сортировка игр сохраняется вместе с поиском после перезагрузки', async ({ page }) => {
    await page.goto('/tabula/games?search=Hades')
    const header = page.getByRole('columnheader', { name: /Последний стрим/ })
    await expect(header).toHaveAttribute('aria-sort', 'descending')
    await header.getByRole('button').click()
    await expect(header).toHaveAttribute('aria-sort', 'ascending')
    await page.reload()
    await expect(header).toHaveAttribute('aria-sort', 'ascending')
    await expect(page.getByPlaceholder('Поиск игры...')).toHaveValue('Hades')
  })

  test('сброс даты стрима удаляет параметр из ссылки', async ({ page }) => {
    await page.goto('/tabula/streams?date=2026-01-12')
    const reset = page.getByRole('button', { name: 'Сбросить дату' })
    await reset.click()
    await expect(page).not.toHaveURL(/[?&]date=/)
    await page.reload()
    await expect(visibleRows(page).first()).toBeVisible()
    await expect(reset).toHaveCount(0)
  })

  test('период и поиск клипов сохраняются в ссылке', async ({ page }) => {
    await page.goto('/tabula/clips')
    const search = page.getByPlaceholder('Поиск по клипам...')
    await search.fill('Portal')
    await page.getByRole('button', { name: 'Месяц', exact: true }).click()
    await expect(page).toHaveURL(/[?&]period=month/)
    await page.reload()
    await expect(search).toHaveValue('Portal')
    await expect(page).toHaveURL(/[?&]period=month/)
  })

  test('в «Играх» фильтр по тегу сужает список', async ({ page }) => {
    await page.goto('/tabula/games')
    await expect(visibleRows(page).first()).toBeVisible()
    await expect(visibleRows(page)).toHaveCount(2)

    await page.getByRole('button', { name: 'Фильтры' }).click()
    await page.getByRole('button', { name: /Жанр: Puzzle/ }).click()

    await expect(visibleRows(page)).toHaveCount(1)
    await expect(visibleRows(page)).toContainText('Portal')
  })

  test('поиск фильтрует список', async ({ page }) => {
    await page.goto('/tabula/games')
    await expect(visibleRows(page).first()).toBeVisible()
    await expect(visibleRows(page)).toHaveCount(2)

    await page.getByPlaceholder('Поиск игры...').fill('Hades')

    await expect(visibleRows(page)).toHaveCount(1)
    await expect(visibleRows(page)).toContainText('Hades')
  })
})

test.describe('страница игры', () => {
  test('открывается и показывает название, ссылки и стримы', async ({ page }) => {
    await page.goto(`/tabula/games/${games[0].id}`)
    await expect(page.getByText(games[0].name, { exact: true }).first()).toBeVisible()

    await expect(page.getByRole('heading', { name: 'Страница игры' })).toBeVisible()
    await expect(page.getByRole('link', { name: 'Steam' }).first()).toBeVisible()
    await expect(page.getByRole('link', { name: 'HowLongToBeat' }).first()).toBeVisible()
    await expect(page.getByText(/Стримы \(/)).toBeVisible()
  })
})

test.describe('адаптив', () => {
  test('на узком экране список не выходит за границы окна', async ({ page }) => {
    await page.setViewportSize({ width: 480, height: 900 })
    await page.goto('/tabula/games')

    await expect(visibleRows(page).first()).toBeVisible()
    await page.getByPlaceholder('Поиск игры...').fill('Portal')
    await expect(visibleRows(page)).toHaveCount(1)
    await expect(visibleRows(page)).toContainText('Portal')
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    )
    expect(overflow).toBeLessThanOrEqual(1)
  })
})

test('показывает загрузку, пустую выдачу и список после сброса поиска', async ({
  page,
  api,
}) => {
  let release!: () => void
  api.gamesReady = new Promise<void>((resolve) => {
    release = resolve
  })
  const loading = page.getByRole('status', { name: 'Загрузка таблицы' })
  try {
    await page.goto('/tabula/games')
    await expect(loading).toBeVisible()
    await expect(page.getByText('Ничего не найдено')).toHaveCount(0)
  } finally {
    release()
  }
  await expect(visibleRows(page)).toHaveCount(2)
  await expect(loading).toBeHidden()
  const search = page.getByPlaceholder('Поиск игры...')
  await search.fill('Нет такой игры')
  await expect(page.getByText('Ничего не найдено')).toBeVisible()
  await expect(visibleRows(page)).toHaveCount(0)
  await search.clear()
  await expect(visibleRows(page)).toHaveCount(2)
})

test('пагинация запрашивает следующую страницу и возвращается к первой', async ({
  page,
  api,
}) => {
  api.catalog = Array.from({ length: 25 }, (_, i) => ({
    ...games[0],
    id: 100 + i,
    rank: i + 1,
    name: 'Игра ' + (i + 1),
  }))
  await page.goto('/tabula/games')
  const rows = visibleRows(page)
  await expect(rows).toHaveCount(24)
  await expect(rows.filter({ hasText: 'Игра 24' })).toHaveCount(1)
  await expect(rows.filter({ hasText: 'Игра 25' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Вперёд' }).click()
  await expect(rows).toHaveCount(1)
  await expect(rows).toContainText('Игра 25')
  await expect(page.getByRole('button', { name: 'Вперёд' })).toBeDisabled()
  await page.getByRole('button', { name: 'Назад' }).click()
  await expect(rows).toHaveCount(24)
  await expect(rows.filter({ hasText: 'Игра 25' })).toHaveCount(0)
})
