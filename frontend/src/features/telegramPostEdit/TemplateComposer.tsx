import { useState } from 'react'
import { cn } from '@/lib/cn'
import { Field, inputClass } from './Field'
import { draftFromSegments, initialTemplateSegments, moveVod, type Draft, type TemplateSegment } from './template'

export function TemplateComposer({
  draft,
  setDraft,
}: {
  draft: Draft
  setDraft: (next: Draft) => void
}) {
  const [segments, setSegments] = useState<TemplateSegment[]>(() => initialTemplateSegments(draft))
  const [dragOver, setDragOver] = useState<number | null>(null)

  const updateSegments = (next: TemplateSegment[]) => {
    setSegments(next)
    setDraft(draftFromSegments(next, draft))
  }

  const moveBlock = (targetIndex: number) => {
    updateSegments(moveVod(segments, targetIndex))
    setDragOver(null)
  }

  return (
    <div className="space-y-3">
      <div>
        <div className="mb-1 flex items-baseline justify-between gap-2 text-xs uppercase tracking-wide text-[var(--text-muted)]">
          <span>Конструктор текста поста</span>
          <span className="normal-case tracking-normal opacity-70">перетащите блок</span>
        </div>
        <div
          className="min-h-36 rounded-md border border-[var(--accent)]/35 bg-[#17212b] p-3 text-[15px] leading-relaxed text-white"
          onDragLeave={() => setDragOver(null)}
        >
          {Array.from({ length: segments.length + 1 }).map((_, index) => (
            <div key={`drop-${index}`}>
              <div
                className={cn(
                  'h-2 rounded transition-colors',
                  dragOver === index ? 'bg-[var(--accent)]/60' : 'bg-transparent',
                )}
                onDragOver={(event) => {
                  event.preventDefault()
                  setDragOver(index)
                }}
                onDrop={(event) => {
                  event.preventDefault()
                  moveBlock(index)
                }}
              />
              {segments[index] ? (
                segments[index].kind === 'text' ? (
                  <textarea
                    value={segments[index].value}
                    onChange={(event) => {
                      const next = [...segments]
                      next[index] = { id: segments[index].id, kind: 'text', value: event.target.value }
                      updateSegments(next)
                    }}
                    rows={Math.max(2, Math.min(7, segments[index].value.split('\n').length + 1))}
                    aria-label="Постоянный текст шаблона"
                    className="block w-full resize-y border-0 bg-transparent p-0 font-mono text-sm leading-relaxed text-white outline-none placeholder:text-white/35"
                    placeholder="Постоянный текст поста"
                  />
                ) : (
                  <button
                    type="button"
                    draggable
                    onDragStart={(event) => {
                      event.dataTransfer.effectAllowed = 'move'
                      event.dataTransfer.setData('text/plain', 'vod')
                    }}
                    className={cn(
                      'my-1 inline-flex cursor-grab items-center rounded border px-2 py-1 text-sm font-medium active:cursor-grabbing',
                      'border-[var(--accent)] bg-[var(--accent)]/20 text-white',
                    )}
                    title="Перетащить блок ссылок на VOD"
                  >
                    🔗 Ссылки на VOD
                  </button>
                )
              ) : null}
            </div>
          ))}
        </div>
        <div className="mt-1 text-[11px] text-[var(--text-muted)]">
          Синие зоны показывают, куда можно переместить переменный блок. Текст внутри поля остаётся постоянным.
        </div>
      </div>

      <div className="rounded-md border border-white/10 bg-black/10 p-3">
        <div className="mb-2 text-xs uppercase tracking-wide text-[var(--text-muted)]">Блоки</div>
        <button
          type="button"
          draggable
          onDragStart={(event) => {
            event.dataTransfer.effectAllowed = 'move'
            event.dataTransfer.setData('text/plain', 'vod')
          }}
          className="rounded border border-[var(--accent)]/50 bg-[var(--accent)]/10 px-2.5 py-1.5 text-sm text-[var(--text)] hover:bg-[var(--accent)]/20"
        >
          🔗 Ссылки на VOD
        </button>
        <div className="mt-3 space-y-3 border-t border-white/10 pt-3 text-xs text-[var(--text-muted)]">
          <div>
            <div className="font-medium text-[var(--text)]">Ссылки на VOD</div>
            <div className="mt-1 leading-relaxed">
              Этот блок повторяется для каждой найденной записи. Внутри можно использовать токен <code className="rounded bg-white/10 px-1">{'{{link}}'}</code> — он станет кликабельной ссылкой.
            </div>
            <div className="mt-1 text-[11px] opacity-80">Пример: 🎥{'{{link}}'}~</div>
          </div>
          <Field label="Содержимое блока" hint="{{link}} обязателен">
            <textarea
              rows={3}
              value={draft.item}
              onChange={(event) => setDraft({ ...draft, item: event.target.value })}
              className={cn(inputClass, 'resize-y font-mono')}
            />
          </Field>
          <Field label="Разделитель" hint="между VOD">
            <textarea
              rows={2}
              value={draft.separator}
              onChange={(event) => setDraft({ ...draft, separator: event.target.value })}
              className={cn(inputClass, 'resize-y font-mono')}
            />
          </Field>
          <Field label="Текст ссылки" hint="виден в Telegram">
            <input
              value={draft.link_label}
              onChange={(event) => setDraft({ ...draft, link_label: event.target.value })}
              className={inputClass}
            />
          </Field>
        </div>
      </div>
    </div>
  )
}
