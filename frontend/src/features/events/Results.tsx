import { Crown, Gamepad2, Megaphone, MessageCircle, Play, Timer, Video } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useClipAwards } from './useRecap'
import { number, time, type Recap } from './recap'
import { Highlights } from './Highlights'

function Ranking({ items, games = false }: { items: Recap['games']; games?: boolean }) {
  return (
    <section className="ny-box ny-ranking">
      <h2>
        {games ? <Gamepad2 /> : <MessageCircle />}
        {games ? 'Игры года' : 'Сруны года'}
      </h2>
      <ol className="mt-3">
        {items.map(({ name, value, image_url }, i) => (
          <li
            key={name + i}
            className="flex items-center gap-2 rounded-lg px-2 py-1 text-sm"
          >
            <span className="ny-place">
              {i === 0 ? <Crown size={19} aria-label="Первое место" /> : i + 1}
            </span>
            <span
              className={
                'relative grid shrink-0 place-items-center overflow-hidden bg-white/10 ' +
                (games ? 'rounded-md' : 'rounded-full') +
                (i === 0 ? ' size-10' : ' size-7')
              }
            >
              {games ? <Gamepad2 size={16} /> : name[0]}
              {image_url && (
                <img
                  src={image_url}
                  key={image_url}
                  alt=""
                  className="absolute size-full object-cover"
                  onError={(e) => (e.currentTarget.hidden = true)}
                />
              )}
            </span>
            <span className="min-w-0 flex-1 truncate" title={name}>
              {name}
            </span>
            <strong className="shrink-0">
              {games ? time(value) : number(value) + ' сообщ.'}
            </strong>
          </li>
        ))}
      </ol>
      {!items.length && 'За 2026 год пока нет данных.'}
    </section>
  )
}

function StreamWinner({
  award,
  marathon = false,
}: {
  award: Recap['marathon']
  marathon?: boolean
}) {
  return (
    <section className="ny-box">
      <h2>
        {marathon ? <Timer /> : <Megaphone />}
        {marathon ? 'Марафон года' : 'Самый шумный день'}
      </h2>
      {award ? (
        <Link
          to={'/streams?stream_id=' + award.stream_id}
          className="block hover:underline"
        >
          <strong>
            {marathon ? time(award.value) : number(award.value) + ' сообщений'}
          </strong>
          <span>
            {new Date(award.started_at + 'Z').toLocaleDateString('ru-RU', {
              timeZone: 'Europe/Moscow',
              day: 'numeric',
              month: 'long',
            })}{' '}
            · {award.title || 'Стрим Tabula'}
          </span>
        </Link>
      ) : (
        'Нет данных'
      )}
    </section>
  )
}

export function Results({ data }: { data: Recap }) {
  const query = useClipAwards()
  const awards = query.isError ? undefined : query.data
  const winner = awards?.clipmaker
  const status = query.isError
    ? 'Не удалось проверить клипы на Twitch.'
    : 'Проверяем клипы на Twitch…'

  return (
    <>
      <Highlights id={data.youtube_id} />
      <dl className="ny-box grid grid-cols-2 gap-y-5 text-center xl:grid-cols-4">
        {[
          [number(data.streams), 'Стримов'],
          [time(data.minutes), 'В эфире'],
          [number(data.peak), 'Пик зрителей'],
          [number(data.messages), 'Сообщений'],
        ].map(([value, label]) => (
          <div key={label} className="flex flex-col-reverse">
            <dt className="text-sm text-slate-300">{label}</dt>
            <dd className="text-lg font-bold text-amber-200 sm:text-2xl">{value}</dd>
          </div>
        ))}
      </dl>
      <div className="grid gap-4 lg:grid-cols-2">
        <Ranking items={data.chatters} />
        <Ranking items={data.games} games />
      </div>
      <div className="ny-awards grid gap-4 xl:grid-cols-3">
        <StreamWinner award={data.marathon} marathon />
        <section className="ny-box">
          <h2>
            <Video />
            Клипмейкер года
          </h2>
          {winner ? (
            <>
              <strong>
                {winner.image_url && (
                  <img
                    className="mr-2 inline-block size-9 rounded-full"
                    alt=""
                    src={winner.image_url}
                    onError={(e) => (e.currentTarget.hidden = true)}
                  />
                )}
                {winner.name}
              </strong>
              <span>
                {number(winner.views)} просмотров · Клипов — {number(winner.count)}
              </span>
            </>
          ) : awards ? (
            'Нет данных'
          ) : (
            status
          )}
        </section>
        <StreamWinner award={data.loudest} />
      </div>
      <section className="ny-box">
        <h2>
          <Play />
          Клипы года
        </h2>
        <ol className="mt-4 grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
          {awards?.clips.map((clip, i) => (
            <li key={clip.url}>
              <a
                className="group block hover:text-amber-200"
                href={clip.url}
                target="_blank"
                rel="noopener noreferrer"
              >
                <div className="relative mb-2 grid aspect-video place-items-center overflow-hidden rounded-xl bg-black/30">
                  {clip.thumbnail_url && (
                    <img
                      loading="lazy"
                      className="absolute size-full object-cover group-hover:opacity-60"
                      src={clip.thumbnail_url}
                      alt=""
                    />
                  )}
                  <Play className="relative drop-shadow-md" fill="white" />
                  <span className="absolute left-2 top-2 rounded bg-black/80 px-2 text-sm">
                    #{i + 1}
                  </span>
                </div>
                <strong className="line-clamp-2 break-words text-sm">{clip.title}</strong>
                <span className="text-xs text-slate-300">
                  Просмотры · {number(clip.views)}
                </span>
              </a>
            </li>
          ))}
        </ol>
        {!awards ? (
          <div role="status">
            {status}{' '}
            {query.isError && <button onClick={() => query.refetch()}>Повторить</button>}
          </div>
        ) : (
          !awards.clips.length && 'За 2026 год пока нет клипов.'
        )}
      </section>
    </>
  )
}
