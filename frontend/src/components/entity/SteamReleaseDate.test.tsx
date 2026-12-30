import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'

import { SteamReleaseDate } from './SteamReleaseDate'

describe('SteamReleaseDate', () => {
  it('shows a timestamp in Moscow with a tooltip', () => {
    const html = renderToStaticMarkup(<SteamReleaseDate date="2027-01-15" time="2027-01-14T22:15:00Z" />)
    expect(html).toContain('15.01.2027')
    expect(html).toContain('>01:15</time>')
    expect(html).toContain('title="примерное время (МСК)"')
  })

  it('keeps a date-only release without a time', () => {
    const html = renderToStaticMarkup(<SteamReleaseDate date="2027-01-14" />)
    expect(html).toContain('14.01.2027')
    expect(html).not.toContain('МСК')
    expect(html).not.toContain('title=')
  })
})
