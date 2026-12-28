import { useState } from 'react'

// Positions along the branch and offsets from its centre, between the baubles.
const bulbs = [
  { along: '9%', offset: -1 },
  { along: '35%', offset: -3, star: true },
  { along: '63%', offset: 2 },
  { along: '90%', offset: -2 },
]

export function FirBranch({
  position = 'top',
}: {
  position?: 'top' | 'bottom' | 'side'
}) {
  // Pick each rhythm once so refetching the rankings never restarts the lights.
  const [timings] = useState(() =>
    bulbs.map(() => ({
      animationDuration: 3.6 + Math.random() * 3.2 + 's',
      animationDelay: -Math.random() * 7 + 's',
    })),
  )

  return (
    <span className={'ny-fir ny-fir-' + position} aria-hidden="true">
      {bulbs.map(({ along, offset, star }, i) => {
        const across = 18 + offset
        return (
          <span
            key={along}
            className={star ? 'ny-bulb ny-star' : 'ny-bulb'}
            style={{
              left: position === 'side' ? across : along,
              top: position === 'side' ? along : across,
              ...timings[i],
            }}
          />
        )
      })}
    </span>
  )
}
