import { describe, expect, it } from 'vitest'
import { draftFromSegments, initialTemplateSegments, moveVod } from './template'

const draft = {
  enabled: true, delay_minutes: '2', header: 'A\n', footer: 'B',
  item: '{{link}}', separator: '\n', link_label: 'VOD',
}

describe('VOD template', () => {
  it.each([
    [0, '', 'A\nB'],
    [1, 'A\n', 'B'],
    [2, 'A\n', 'B'],
    [3, 'A\nB', ''],
  ] as const)('moves the block into gap %i without mutating the draft', (gap, header, footer) => {
    const segments = initialTemplateSegments(draft)
    const next = moveVod(segments, gap)
    expect(draftFromSegments(next, draft)).toEqual({ ...draft, header, footer })
    expect(segments).toEqual(initialTemplateSegments(draft))
    expect(draftFromSegments(moveVod(next, gap === 0 ? 2 : 1), draft)).toEqual(draft)
  })
})
