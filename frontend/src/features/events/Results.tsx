import {
  Crown,
  Eye,
  Gamepad2,
  Megaphone,
  MessageCircle,
  Play,
  Timer,
  Video,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { UserName } from '@/components/entity/UserName'
import type { components } from '@/api/schema'
import { useClipAwards } from './useRecap'
import { number, time, type Recap } from './recap'
import { FirBranch } from './FirBranch'
import { Highlights } from './Highlights'

type Clipmaker = components['schemas']['Clipmaker']

function Views({ value }: { value: number | null }) {
  return (
    <span className="flex shrink-0 items-center gap-1" title="Просмотры">
      <Eye size={14} aria-hidden="true" />
      <span className="sr-only">Просмотры · </span>
      {number(value)}
    </span>
  )
}

function Place({ index }: { index: number }) {
  return (
    <span className="ny-place">
      {index === 0 ? <Crown size={18} aria-label="Первое место" /> : index + 1}
    </span>
  )
}

function Ranking({
  items,
  kind,
  status,
}: {
  items: (Recap['games'][number] | Recap['chatters'][number] | Clipmaker)[]
  kind: 'games' | 'chat' | 'makers'
  status?: string
}) {
  const games = kind === 'games'
  return (
    <section className={'ny-box ny-ranking ny-' + kind}>
      <FirBranch />
      <FirBranch position={games ? 'bottom' : 'side'} />
      <h2>
        {games ? <Gamepad2 /> : kind === 'chat' ? <MessageCircle /> : <Video />}
        {games ? 'Игры года' : kind === 'chat' ? 'Сруны года' : 'Клипмейкеры года'}
      </h2>
      <ol>
        {items.map((item, i) => {
          const { name, image_url } = item
          return (
            <li key={name + i} className="flex items-center gap-2">
              <Place index={i} />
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
                {'views' in item ? (
                  <UserName creator={item.creator_user_id}>{name}</UserName>
                ) : 'login' in item ? (
                  <UserName login={item.login}>{name}</UserName>
                ) : (
                  name
                )}
              </span>
              <strong>
                {'views' in item ? (
                  <>
                    <Views value={item.views} />
                    <small className="block font-normal">
                      Клипов — {number(item.count)}
                    </small>
                  </>
                ) : games ? (
                  time(item.value)
                ) : (
                  number(item.value) + ' сообщ.'
                )}
              </strong>
            </li>
          )
        })}
      </ol>
      {!items.length && (status ?? 'За 2026 год пока нет данных.')}
    </section>
  )
}

function Streams({
  items,
  marathon = false,
}: {
  items: Recap['marathons'] | Recap['loudest']
  marathon?: boolean
}) {
  return (
    <section className={'ny-box ny-ranking ' + (marathon ? 'ny-long' : 'ny-loud')}>
      <FirBranch />
      <FirBranch position="side" />
      <h2>
        {marathon ? <Timer /> : <Megaphone />}
        {marathon ? 'Марафоны года' : 'Самые шумные дни'}
      </h2>
      <ol>
        {items.map((award, i) => (
          <li key={award.stream_id}>
            <Link
              to={'/tabula/streams?stream_id=' + award.stream_id}
              className="flex items-center gap-2 hover:underline"
            >
              <Place index={i} />
              <span className="min-w-0 flex-1">
                {new Date(award.started_at + 'Z').toLocaleDateString('ru-RU', {
                  timeZone: 'Europe/Moscow',
                  day: 'numeric',
                  month: 'long',
                })}
                <small
                  className="block truncate text-slate-300"
                  title={award.title ?? undefined}
                >
                  {award.title || 'Стрим Tabula'}
                </small>
              </span>
              <strong>
                {'messages_per_second' in award
                  ? award.messages_per_second.toLocaleString('ru-RU', {
                      maximumSignificantDigits: 3,
                    }) + ' сообщ./с'
                  : time(award.duration_minutes)}
              </strong>
            </Link>
          </li>
        ))}
      </ol>
      {!items.length && 'Нет данных'}
    </section>
  )
}

export function Results({ data }: { data: Recap }) {
  const query = useClipAwards()
  const awards = query.isError ? undefined : query.data
  const status = query.isError
    ? 'Не удалось проверить клипы на Twitch.'
    : 'Проверяем клипы на Twitch…'

  return (
    <>
      <dl className="ny-box ny-stats grid grid-cols-2 gap-y-3 text-center sm:grid-cols-4">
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
      <div className="ny-crest">
        <Highlights id={data.youtube_id} />
        <Ranking items={data.chatters} kind="chat" />
        <Ranking
          items={awards?.clipmakers ?? []}
          kind="makers"
          status={awards ? undefined : status}
        />
        <Streams items={data.marathons} marathon />
        <Streams items={data.loudest} />
        <Ranking items={data.games} kind="games" />
      </div>
      <section className="ny-box">
        <h2>
          <Play />
          Клипы года
        </h2>
        <ol className="mt-4 grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
          {awards?.clips.map((clip, i) => (
            <li key={clip.url} className="min-w-0">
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
                <strong className="block truncate text-sm" title={clip.title}>
                  {clip.title}
                </strong>
                <span className="mt-1 flex items-center justify-between gap-2 text-xs text-slate-300">
                  <span className="truncate" title={clip.creator_name ?? undefined}>
                    {clip.creator_name ? (
                      <UserName creator={clip.creator_user_id}>
                        {clip.creator_name}
                      </UserName>
                    ) : (
                      'Автор неизвестен'
                    )}
                  </span>
                  <Views value={clip.views} />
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
