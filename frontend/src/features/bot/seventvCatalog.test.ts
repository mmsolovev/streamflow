import { expect, it } from 'vitest'
import { analogue, compareSets, parseSetId, themeIndex } from './seventvCatalog'

const item = (id: string, alias: string) => ({ id, alias, defaultName: alias, tags: [] })

it('matches exact aliases before case variants and keeps both differences', () => {
  const rows = compareSets(
    [item('1', 'Cat'), item('2', 'cat'), item('3', 'Pog'), item('4', 'Hi')],
    [item('2', 'cat'), item('1', 'CAT'), item('5', 'pog'), item('6', 'Bye')],
  )
  expect(rows.map((row) => row.flags)).toEqual([
    ['missing'],
    ['casing'],
    ['same'],
    ['casing', 'image'],
    ['extra'],
  ])
  expect(rows[0].right?.alias).toBe('Bye')
  expect(rows[1].right?.alias).toBe('CAT')
  expect(rows[4].left?.alias).toBe('Hi')
})

it('accepts set links and IDs and rejects unrelated links', () => {
  const id = '61e4710877175547b4258856'
  expect(parseSetId(id)).toBe(id)
  expect(parseSetId('https://7tv.app/emote-sets/' + id + '?page=1')).toBe(id)
  expect(parseSetId('https://example.org/emote-sets/' + id)).toBeUndefined()
  expect(parseSetId('https://7tv.app/emotes/' + id)).toBeUndefined()
})

it('suggests the channel alias by original name or tag', () => {
  const index = themeIndex([{ ...item('1', 'Кот'), defaultName: 'CatJam' }])
  expect(analogue(item('2', 'XmasCatJam'), 'christmas', index)).toBe('Кот')
  expect(analogue({ ...item('3', 'Holiday'), tags: ['catjam'] }, 'winter', index)).toBe(
    'Кот',
  )
  expect(analogue(item('4', 'Tree'), 'winter', index)).toBeUndefined()
})
