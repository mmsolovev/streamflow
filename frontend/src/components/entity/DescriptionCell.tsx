import { useSearchParams } from 'react-router-dom'

export function DescriptionCell({ text, stateKey }: { text: string; stateKey: string }) {
  const [searchParams, setSearchParams] = useSearchParams()
  if (!text) return null

  const canExpand = text.length > 200
  const expanded = searchParams.getAll('expanded').includes(stateKey)

  const toggleExpanded = () => {
    setSearchParams((previous) => {
      const next = new URLSearchParams(previous)
      const expandedKeys = next.getAll('expanded')
      next.delete('expanded')
      const isExpanded = expandedKeys.includes(stateKey)
      for (const key of expandedKeys) {
        if (key !== stateKey) next.append('expanded', key)
      }
      if (!isExpanded) next.append('expanded', stateKey)
      return next
    }, { replace: true })
  }

  return (
    <span className="min-w-0" title={text}>
      <span className={expanded ? 'break-words text-sm leading-5' : 'line-clamp-4 break-words text-sm leading-5'}>
        {text}
      </span>
      {canExpand ? (
        <button
          type="button"
          onClick={(event) => { event.stopPropagation(); toggleExpanded() }}
          className="mt-1 block text-xs text-[var(--text-muted)] underline decoration-dotted underline-offset-2 hover:text-[var(--text)]"
        >
          {expanded ? 'Свернуть' : 'Показать полностью'}
        </button>
      ) : null}
    </span>
  )
}
