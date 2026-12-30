import { UserName } from '@/components/entity/UserName'
import { SectionBar } from '@/components/layout/SectionBar'
import { SectionPanel } from '@/components/layout/SectionPanel'
import { useRecap } from '@/features/events/useRecap'
import { Results } from '@/features/events/Results'
import { WinterSky } from '@/features/events/WinterSky'
import './recap.css'

export default function RecapPage() {
  const query = useRecap()
  return (
    <div data-section="ng2027" className="flex flex-1 flex-col bg-[var(--section-bg)]">
      <SectionBar />
      <div className="flex flex-1">
        <SectionPanel />
        <div className="min-w-0 flex-1 p-3 sm:p-6">
          <div className="ny mx-auto grid max-w-7xl grid-cols-1 gap-4">
            <header className="ny-sky relative grid min-h-36 place-content-center overflow-hidden rounded-3xl text-center">
              <WinterSky />
              <div className="relative">
                <p className="text-sm font-bold uppercase tracking-[.3em] text-amber-200">
                  <UserName login="tabula">Tabula</UserName>
                </p>
                <h1 className="my-2 text-3xl font-black sm:text-4xl">Итоги 2026</h1>
                <p>С Новым 2027 годом!</p>
              </div>
            </header>
            {query.data ? (
              <Results data={query.data} />
            ) : query.isError ? (
              <div role="alert">
                Не удалось загрузить итоги.{' '}
                <button onClick={() => query.refetch()}>Повторить</button>
              </div>
            ) : (
              <p role="status">Собираем итоги года…</p>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
