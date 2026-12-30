import type { components } from '@/api/schema'
import { api } from '@/api/client'

export type Emote = components['schemas']['SevenTvEmote']
export type Collection = components['schemas']['SevenTvSet']
export type Results = components['schemas']['SevenTvSearch']

export function parseSetId(input: string) {
  const id = input
    .trim()
    .replace(/^(?:https?:\/\/)?(?:www\.)?7tv\.(?:app|io)\/emote-sets\//i, '')
  return /^([a-z0-9_-]{20,40})(?:[/?#].*)?$/i.exec(id)?.[1]
}

export type Period = { days: number } | { start: string; end: string }

export async function readHistory(
  signal: AbortSignal,
  page: number,
  query: string,
  setId: string,
) {
  return (
    await api.get<components['schemas']['SevenTvHistory']>('/7tv/history', {
      signal,
      params: { page, query, set_id: setId || undefined },
    })
  ).data
}

export async function readPopularity(
  signal: AbortSignal,
  period: Period,
  set_id?: string,
) {
  const { data } = await api.get<components['schemas']['SevenTvPopularity']>(
    '/7tv/popularity',
    {
      signal,
      params: { ...period, set_id },
    },
  )
  return { counts: new Map(Object.entries(data.counts)), partial: data.partial }
}

export async function readChoices(signal: AbortSignal) {
  const { data } = await api.get<components['schemas']['SevenTvSetChoice'][]>(
    '/7tv/sets',
    { signal },
  )
  return data
}

export async function readSet(signal: AbortSignal, id?: string) {
  return (await api.get<Collection>('/7tv/set', { signal, params: { set_id: id } })).data
}

export async function searchTag(
  signal: AbortSignal,
  tag: string,
  query: string,
  page: number,
) {
  return (await api.get<Results>('/7tv/search', { signal, params: { tag, query, page } }))
    .data
}

export const labels = {
  missing: 'Добавить в активный',
  extra: 'Только в активном',
  casing: 'Регистр',
  image: 'Другая картинка',
  same: 'Совпадают',
}
export type Difference = keyof typeof labels
export type Pair = { left?: Emote; right?: Emote; flags: Difference[] }

export function compareSets(active: Emote[], other: Emote[]): Pair[] {
  // Reserve exact aliases first so a case variant cannot take their place.
  const groups = new Map<string, Set<Emote>>()
  for (const item of other) {
    const key = item.alias.toLowerCase()
    const group = groups.get(key) ?? new Set<Emote>()
    group.add(item)
    groups.set(key, group)
  }
  const pairs = new Map<Emote, Emote>()
  for (const exact of [true, false]) {
    for (const item of active) {
      if (pairs.has(item)) continue
      const group = groups.get(item.alias.toLowerCase())
      if (!group?.size) continue
      const candidates = [...group].filter((x) => !exact || x.alias === item.alias)
      const match = candidates.find((x) => x.id === item.id) ?? candidates[0]
      if (match) {
        pairs.set(item, match)
        group.delete(match)
      }
    }
  }
  const rows: Pair[] = []
  for (const group of groups.values()) {
    for (const right of group) rows.push({ right, flags: ['missing'] })
  }
  for (const left of active) {
    const right = pairs.get(left)
    const flags: Difference[] = []
    if (!right) flags.push('extra')
    else {
      if (left.alias !== right.alias) flags.push('casing')
      if (left.id !== right.id) flags.push('image')
    }
    rows.push({ left, right, flags: flags.length ? flags : ['same'] })
  }
  return rows
}

export function themeIndex(active: Emote[]) {
  const names = new Map<string, string>()
  for (const item of active) {
    names.set(item.defaultName.toLowerCase(), item.alias)
  }
  for (const item of active) names.set(item.alias.toLowerCase(), item.alias)
  return names
}

export function analogue(item: Emote, tag: string, names: Map<string, string>) {
  const name = item.defaultName.toLowerCase()
  const season = tag === 'christmas' ? ['christmas', 'xmas', 'santa'] : [tag]
  const candidates = [name]
  for (const word of season) {
    if (word && name.includes(word))
      candidates.push(name.replaceAll(word, '').replace(/^[_-]+|[_-]+$/g, ''))
  }
  candidates.push(
    ...item.tags.map((t) => t.toLowerCase()).filter((t) => !season.includes(t)),
  )
  for (const candidate of candidates) {
    const alias = names.get(candidate)
    if (alias) return alias
  }
}
