import { SectionBar } from '@/components/layout/SectionBar'
import { SectionPanel } from '@/components/layout/SectionPanel'
import { Board } from '@/features/lotto/Board'
import { useLottoState } from '@/features/lotto/useLottoState'
import './lotto.css'

export default function LottoPage() {
  const query = useLottoState()
  return (
    <div data-section="lotto" className="flex flex-1 flex-col bg-[var(--section-bg)]">
      <SectionBar />
      <div className="flex flex-1">
        <SectionPanel />
        <div className="min-w-0 flex-1 p-3 sm:p-6">
          <div className="lot mx-auto grid max-w-7xl grid-cols-1 gap-5">
            {query.isError && (
              <p role="alert">Нет связи с игрой. Восстанавливаем соединение…</p>
            )}
            {query.data ? (
              <Board game={query.data} key={query.data.round_id} />
            ) : (
              query.isLoading && <p role="status">Загрузка…</p>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
