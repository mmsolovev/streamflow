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
  { path: '/games', title: 'Игры' },
  { path: '/streams', title: 'Стримы' },
  { path: '/releases', title: 'Релизы' },
  { path: '/recommendations', title: 'Советы' },
  { path: '/hltb', title: 'HowLongToBeat' },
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

test.describe('фильтры', () => {
  test('сортировка игр сохраняется вместе с поиском после перезагрузки', async ({ page }) => {
    await page.goto('/games?search=Hades')
    const header = page.getByRole('columnheader', { name: /Последний стрим/ })
    await expect(header).toHaveAttribute('aria-sort', 'descending')
    await header.getByRole('button').click()
    await expect(header).toHaveAttribute('aria-sort', 'ascending')
    await page.reload()
    await expect(header).toHaveAttribute('aria-sort', 'ascending')
    await expect(page.getByPlaceholder('Поиск игры...')).toHaveValue('Hades')
  })

  test('сброс даты стрима удаляет параметр из ссылки', async ({ page }) => {
    await page.goto('/streams?date=2026-01-12')
    const reset = page.getByRole('button', { name: 'Сбросить дату' })
    await reset.click()
    await expect(page).not.toHaveURL(/[?&]date=/)
    await page.reload()
    await expect(visibleRows(page).first()).toBeVisible()
    await expect(reset).toHaveCount(0)
  })

  test('период и поиск клипов сохраняются в ссылке', async ({ page }) => {
    await page.goto('/media/clips')
    const search = page.getByPlaceholder('Поиск по клипам...')
    await search.fill('Portal')
    await page.getByRole('button', { name: 'Месяц', exact: true }).click()
    await expect(page).toHaveURL(/[?&]period=month/)
    await page.reload()
    await expect(search).toHaveValue('Portal')
    await expect(page).toHaveURL(/[?&]period=month/)
  })

  test('в «Играх» фильтр по тегу сужает список', async ({ page }) => {
    await page.goto('/games')
    await expect(visibleRows(page).first()).toBeVisible()
    await expect(visibleRows(page)).toHaveCount(2)

    await page.getByRole('button', { name: 'Фильтры' }).click()
    await page.getByRole('button', { name: /Жанр: Puzzle/ }).click()

    await expect(visibleRows(page)).toHaveCount(1)
    await expect(visibleRows(page)).toContainText('Portal')
  })

  test('поиск фильтрует список', async ({ page }) => {
    await page.goto('/games')
    await expect(visibleRows(page).first()).toBeVisible()
    await expect(visibleRows(page)).toHaveCount(2)

    await page.getByPlaceholder('Поиск игры...').fill('Hades')

    await expect(visibleRows(page)).toHaveCount(1)
    await expect(visibleRows(page)).toContainText('Hades')
  })
})

test.describe('страница игры', () => {
  test('открывается и показывает название, ссылки и стримы', async ({ page }) => {
    await page.goto(`/games/${games[0].id}`)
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
    await page.goto('/games')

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
    await page.goto('/games')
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
  await page.goto('/games')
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
