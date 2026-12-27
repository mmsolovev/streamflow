import type { PostEditSettings } from './types'

export interface Draft {
  enabled: boolean
  delay_minutes: string
  header: string
  item: string
  separator: string
  footer: string
  link_label: string
}

export function toDraft(settings: PostEditSettings): Draft {
  return {
    enabled: settings.enabled,
    delay_minutes: String(Math.round(settings.delay_seconds / 6) / 10),
    header: settings.header,
    item: settings.item,
    separator: settings.separator,
    footer: settings.footer,
    link_label: settings.link_label,
  }
}

export type TemplateSegment =
  | { id: string; kind: 'text'; value: string }
  | { id: string; kind: 'vod' }

export function initialTemplateSegments(draft: Draft): TemplateSegment[] {
  return [
    { id: 'text-before', kind: 'text', value: draft.header },
    { id: 'vod', kind: 'vod' },
    { id: 'text-after', kind: 'text', value: draft.footer },
  ]
}

export function draftFromSegments(segments: TemplateSegment[], draft: Draft): Draft {
  const blockIndex = segments.findIndex((segment) => segment.kind === 'vod')
  if (blockIndex < 0) return draft
  const text = (part: TemplateSegment[]) =>
    part.map((segment) => segment.kind === 'text' ? segment.value : '').join('')
  return {
    ...draft,
    header: text(segments.slice(0, blockIndex)),
    footer: text(segments.slice(blockIndex + 1)),
  }
}

export function moveVod(segments: TemplateSegment[], targetIndex: number): TemplateSegment[] {
  const blockIndex = segments.findIndex((segment) => segment.kind === 'vod')
  if (blockIndex < 0) return segments
  const next = [...segments]
  const [block] = next.splice(blockIndex, 1)
  // Drop targets are gaps in the original list, before removing the block.
  next.splice(targetIndex > blockIndex ? targetIndex - 1 : targetIndex, 0, block)
  return next
}
