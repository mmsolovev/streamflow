import { useState } from 'react'
import { isAxiosError } from 'axios'
import { Clapperboard, Snowflake } from 'lucide-react'
import { useAuth } from '@/features/auth/context'
import { FirBranch } from './FirBranch'
import { useSaveVideo } from './useRecap'

export function Highlights({ id }: { id: string | null }) {
  const { canEdit } = useAuth()
  const [editing, setEditing] = useState(false)
  const save = useSaveVideo(() => setEditing(false))
  return (
    <section className="ny-box ny-feature">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2>
          <Clapperboard />
          Новогодняя нарезка
        </h2>
        {canEdit && !editing && (
          <button
            onClick={() => {
              save.reset()
              setEditing(true)
            }}
          >
            Редактировать
          </button>
        )}
      </div>
      {canEdit && editing && (
        <form
          className="mt-4 flex flex-wrap gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            save.mutate(String(new FormData(e.currentTarget).get('url')).trim())
          }}
        >
          <input
            aria-label="Ссылка на YouTube"
            className="min-w-0 grow rounded-lg border border-white/30 p-2"
            required
            type="url"
            name="url"
            placeholder="https://youtu.be/…"
            defaultValue={id ? 'https://youtu.be/' + id : ''}
          />
          <button disabled={save.isPending}>Сохранить</button>
          <button
            type="button"
            disabled={save.isPending}
            onClick={() => setEditing(false)}
          >
            Отмена
          </button>
          {id && (
            <button
              type="button"
              disabled={save.isPending}
              onClick={() => save.mutate(null)}
            >
              Убрать видео
            </button>
          )}
          {save.isError && (
            <p className="w-full" role="alert">
              {isAxiosError(save.error) && save.error.response?.status === 422
                ? 'Проверьте ссылку на YouTube.'
                : 'Не удалось сохранить видео. Попробуйте снова.'}
            </p>
          )}
        </form>
      )}
      {id ? (
        <iframe
          className="mx-auto mt-5 aspect-video w-full max-w-4xl rounded-xl"
          title="Новогодняя нарезка Tabula за 2026 год"
          src={'https://www.youtube-nocookie.com/embed/' + id}
          allowFullScreen
        />
      ) : (
        <div className="ny-empty mt-4 grid min-h-64 place-content-center justify-items-center gap-3 rounded-xl text-center">
          <Snowflake size={36} />
          Скоро здесь появятся лучшие моменты 2026 года
        </div>
      )}
      <FirBranch />
    </section>
  )
}
