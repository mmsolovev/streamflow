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
          {
            title: 'Момент эфира',
            creator_name: 'Автор клипа',
            creator_user_id: 42,
            url: '/dev#clip',
            views: 55,
            thumbnail_url: null,
          },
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
  await expect(page.getByText('Автор клипа')).toBeVisible()
  await expect(page.getByText('Зритель года')).toBeVisible()
  expect([summaries, attempts]).toEqual([1, 2])
})

test('пять мест в каждой номинации и десять клипов без горизонтальной прокрутки', async ({
  page,
}) => {
  const path = '**/api/v1/events/ng2027'
  const people = Array.from({ length: 5 }, (_, i) => ({
    login: 'viewer_' + i,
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
        loudest: streams.map((item, i) => ({
          ...item,
          messages_per_second: 2.5 / (i + 1),
        })),
        youtube_id: null,
      },
    }),
  )
  await page.route(path + '/clips', (route) =>
    route.fulfill({
      json: {
        clipmakers: people.map((item, i) => ({
          ...item,
          creator_user_id: i + 1,
          count: 12345 - i,
          views: i === 0 ? 123456789 : 50000 - i,
        })),
        clips: Array.from({ length: 10 }, (_, i) => ({
          title: 'Момент ' + (i + 1) + ' длинное название клипа '.repeat(6),
          creator_name: 'Автор с очень длинным ником ' + i,
          creator_user_id: i + 1,
          views: 123456789 - i,
          url: '/dev#' + i,
          thumbnail_url: null,
        })),
      },
    }),
  )
  await page.goto('/tabula/ng2027')
  await expect(page.getByText('2,5 сообщ./с')).toBeVisible()
  await expect(page.locator('.ny-crest li')).toHaveCount(25)
  await expect(page.getByRole('link', { name: /Момент/ })).toHaveCount(10)
  for (const width of [1600, 1280, 1200, 900, 640, 375, 320]) {
    await page.setViewportSize({ width, height: 1000 })
    const titles = page.locator('.ny a strong[title]')
    await expect(titles).toHaveCount(10)
    expect(
      await titles.evaluateAll((elements) =>
        elements.every(
          (el) =>
            el.scrollWidth > el.clientWidth &&
            getComputedStyle(el).textOverflow === 'ellipsis' &&
            getComputedStyle(el).whiteSpace === 'nowrap',
        ),
      ),
    ).toBe(true)
    expect(
      await page
        .locator('.ny-makers strong')
        .evaluateAll((elements) =>
          elements.every(
            (el) =>
              el.scrollWidth <= el.clientWidth + 1 &&
              getComputedStyle(el.querySelector('small')!).display === 'block',
          ),
        ),
      `Клипмейкеры при ${width}px`,
    ).toBe(true)
    await expect
      .poll(() => page.locator('.ny').evaluate((el) => el.scrollWidth <= el.clientWidth))
      .toBe(true)
  }
})
