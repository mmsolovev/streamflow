import { expect, test } from './fixtures.ts'

test('итоги остаются видимыми при 503, повтор загружает только клипы', async ({
  page,
}) => {
  const path = '**/api/v1/events/ng2027'
  let summaries = 0
  let attempts = 0
  await page.route(path, (route) => {
    summaries++
    return route.fulfill({
      json: {
        streams: 100,
        minutes: 90,
        peak: 300,
        messages: 200,
        games: [{ name: 'Лунный экспресс', value: 90, image_url: null }],
        chatters: [],
        loudest: [],
        marathons: [],
        youtube_id: null,
      },
    })
  })
  await page.route(path + '/clips', (route) => {
    if (++attempts === 1)
      return route.fulfill({
        status: 503,
        json: { detail: { code: 'clips_unavailable' } },
      })
    return route.fulfill({
      json: {
        clips: [
          { title: 'Момент эфира', url: '/dev#clip', views: 55, thumbnail_url: null },
        ],
        clipmakers: [{ name: 'Зритель года', views: 55, count: 1, image_url: null }],
      },
    })
  })
  await page.goto('/tabula/ng2027')
  await expect(page.getByText('Лунный экспресс')).toBeVisible()
  await page.getByRole('button', { name: 'Повторить' }).click()
  await expect(page.getByRole('link', { name: /Момент эфира/ })).toHaveAttribute(
    'href',
    '/dev#clip',
  )
  await expect(page.getByText('Зритель года')).toBeVisible()
  expect([summaries, attempts]).toEqual([1, 2])
})

test('пять мест в каждой номинации и десять клипов без горизонтальной прокрутки', async ({
  page,
}) => {
  const path = '**/api/v1/events/ng2027'
  const people = Array.from({ length: 5 }, (_, i) => ({
    name: 'Зритель ' + (i + 1),
    value: 12000 - i,
    image_url: null,
  }))
  const streams = people.map((_, i) => ({
    stream_id: i + 1,
    started_at: '2026-09-12T19:00:00',
    duration_minutes: 600 - i,
    title: 'Невероятно длинное название стрима ' + i,
  }))
  await page.route(path, (route) =>
    route.fulfill({
      json: {
        streams: 123,
        minutes: 20000,
        peak: 789,
        messages: 123456,
        chatters: people,
        games: people.map((item, i) => ({ ...item, name: 'Игра ' + (i + 1) })),
        marathons: streams,
        loudest: streams.map((item, i) => ({ ...item, seconds_per_message: 2.5 + i })),
        youtube_id: null,
      },
    }),
  )
  await page.route(path + '/clips', (route) =>
    route.fulfill({
      json: {
        clipmakers: people.map((item, i) => ({
          ...item,
          count: 20 - i,
          views: 50000 - i,
        })),
        clips: Array.from({ length: 10 }, (_, i) => ({
          title: 'Момент ' + (i + 1),
          views: 500 - i,
          url: '/dev#' + i,
          thumbnail_url: null,
        })),
      },
    }),
  )
  await page.goto('/tabula/ng2027')
  await expect(page.getByText('2,5 с/сообщ.')).toBeVisible()
  await expect(page.locator('.ny-crest li')).toHaveCount(25)
  await expect(page.getByRole('link', { name: /Момент/ })).toHaveCount(10)
  for (const width of [1600, 1280, 900, 375]) {
    await page.setViewportSize({ width, height: 1000 })
    await expect
      .poll(() => page.locator('.ny').evaluate((el) => el.scrollWidth <= el.clientWidth))
      .toBe(true)
  }
})
