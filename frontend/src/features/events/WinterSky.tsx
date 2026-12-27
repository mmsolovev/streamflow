export function WinterSky() {
  return (
    <svg
      aria-hidden="true"
      className="absolute inset-0 size-full"
      viewBox="0 0 1100 240"
      preserveAspectRatio="xMidYMid slice"
    >
      <defs>
        <pattern id="snow" width="119" height="97" patternUnits="userSpaceOnUse">
          <g fill="#fff">
            <circle cx="12" cy="24" r="1.6" />
            <circle cx="76" cy="65" r="1" />
            <circle cx="98" cy="12" r=".8" />
            <circle cx="32" cy="87" r=".8" />
          </g>
          <path fill="#ffdf9b" d="M58 28l1.5 5 4 1-4 1-1.5 5-1.5-5-4-1 4-1z" />
        </pattern>
        <path
          id="pine"
          d="M0 0l-22 51 10-4-22 44 14-5-26 51 46-9 46 9-26-51 14 5-22-44 10 4z"
        />
        <g id="forest">
          {Array.from({ length: 10 }, (_, i) => (
            <use
              key={i}
              href="#pine"
              transform={`translate(${i * 48} ${66 + i * 17 + (i % 3) * 17}) scale(${1.65 - i * 0.12})`}
            />
          ))}
        </g>
      </defs>
      <rect width="1100" height="240" fill="url(#snow)" opacity=".65" />
      <circle cx="880" cy="93" r="48" fill="#ffdf99" opacity=".1" />
      <circle cx="880" cy="93" r="36" fill="#ffe6af" />
      {[0, 1].map((side) => (
        <g key={side} transform={side ? 'translate(1100 0) scale(-1 1)' : ''}>
          <use href="#forest" fill="#266266" transform="translate(70 16)" />
          <use href="#forest" fill="#10383e" />
          <use href="#forest" fill="#09232c" transform="translate(-48 20)" />
          {[105, 185, 243].map((x, i) => (
            <g key={x} transform={`translate(${x} ${[72, 115, 48][i]})`}>
              <path d="M0 -120V0" stroke="#ffdd99" />
              <rect x="-5" y="-5" width="10" height="8" rx="2" fill="#ffdd99" />
              <circle cy="19" r="19" fill={['#ef6265', '#ffca74', '#55c9b0'][i]} />
              <path
                d="M-18 15l9 7 9-7 9 7 9-7"
                stroke="#fff6db"
                strokeWidth="3"
                fill="none"
              />
            </g>
          ))}
        </g>
      ))}
    </svg>
  )
}
