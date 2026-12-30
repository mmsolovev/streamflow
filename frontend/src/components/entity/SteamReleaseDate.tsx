const moscowTime = new Intl.DateTimeFormat('ru-RU', {
  timeZone: 'Europe/Moscow',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

export function SteamReleaseDate({ date, time }: { date: string; time?: string | null }) {
  return (
    <span className="flex flex-col items-center leading-tight">
      <time dateTime={date}>{date.split('-').reverse().join('.')}</time>
      {time && (
        <time dateTime={time} title="примерное время (МСК)">
          {moscowTime.format(new Date(time))}
        </time>
      )}
    </span>
  )
}
