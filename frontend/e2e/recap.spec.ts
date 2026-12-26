import { expect, test } from './fixtures.ts'

test('итоги остаются видимыми при 503, повтор загружает только клипы', async ({ page }) => {
  const path = '**/api/v1/events/ng2027'
  let summaries = 0
  let attempts = 0
  await page.route(path, (route) => {
    summaries++
    return route.fulfill({
      json: {
        streams: 100, minutes: 90, peak: 300, messages: 200,
        games: [{ name: 'Лунный экспресс', value: 90, image_url: null }],
        chatters: [], loudest: null, marathon: null, youtube_id: null,
      },
    })
  })
  await page.route(path + '/clips', (route) => {
    if (++attempts === 1)
      return route.fulfill({ status: 503, json: { detail: { code: 'clips_unavailable' } } })
    return route.fulfill({
      json: {
        clips: [{ title: 'Момент эфира', url: '/dev#clip', views: 55, thumbnail_url: null }],
        clipmaker: { name: 'Зритель года', views: 55, count: 1, image_url: null },
      },
    })
  })
  await page.goto('/events')
  await expect(page.getByText('Лунный экспресс')).toBeVisible()
  await page.getByRole('button', { name: 'Повторить' }).click()
  await expect(page.getByRole('link', { name: /Момент эфира/ })).toHaveAttribute('href', '/dev#clip')
  await expect(page.getByText('Зритель года')).toBeVisible()
  expect([summaries, attempts]).toEqual([1, 2])
})
