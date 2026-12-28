import { lazy } from 'react'
import { Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'

import { AppLayout } from '@/components/layout/AppLayout'
import { TABULA_ROOT, tabulaRedirect } from '@/config/routes'
import { ProtectedRoute } from '@/features/auth/ProtectedRoute'
import { NotFoundPage } from '@/pages/NotFoundPage'
import { PrivacyPage } from '@/pages/PrivacyPage'

const AdminPage = lazy(() =>
  import('@/pages/AdminPage').then((module) => ({ default: module.AdminPage })),
)
const BotPage = lazy(() =>
  import('@/pages/BotPage').then((module) => ({ default: module.BotPage })),
)
const BotCommandDetailPage = lazy(() =>
  import('@/pages/BotCommandDetailPage').then((module) => ({ default: module.BotCommandDetailPage })),
)
const GameDetailPage = lazy(() =>
  import('@/pages/GameDetailPage').then((module) => ({ default: module.GameDetailPage })),
)
const LottoPage = lazy(() => import('@/pages/LottoPage'))
const RecapPage = lazy(() => import('@/pages/RecapPage'))
const MediaPage = lazy(() =>
  import('@/pages/MediaPage').then((module) => ({ default: module.MediaPage })),
)
const StatsPage = lazy(() =>
  import('@/pages/StatsPage').then((module) => ({ default: module.StatsPage })),
)

function RedirectOldPage() {
  const { pathname, search, hash, state } = useLocation()
  const target = tabulaRedirect(pathname)
  return target
    ? <Navigate to={{ pathname: target, search, hash }} state={state} replace />
    : <NotFoundPage />
}

export default function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route path={TABULA_ROOT}>
          <Route index element={<RedirectOldPage />} />
          <Route path="games/:gameId" element={<GameDetailPage />} />
          <Route path="games" element={<StatsPage section="games" />} />
          <Route path="streams" element={<StatsPage section="streams" />} />
          <Route path="calendar" element={<StatsPage section="calendar" />} />
          <Route path="releases" element={<StatsPage section="releases" />} />
          <Route path="recs" element={<StatsPage section="recommendations" />} />
          <Route path="movies" element={<StatsPage section="movies" />} />
          <Route path="hltb" element={<StatsPage section="hltb" />} />
          <Route path="recordings" element={<MediaPage section="recordings" />} />
          <Route path="clips" element={<MediaPage section="clips" />} />
          <Route path="privacy" element={<PrivacyPage />} />
          <Route path="commands/:commandName" element={<BotCommandDetailPage />} />
          <Route path="commands" element={<BotPage section="commands" />} />
          <Route
            path="logs"
            element={<ProtectedRoute><BotPage section="logs" /></ProtectedRoute>}
          />
          <Route path="ng2027" element={<RecapPage />} />
          <Route path="lotto" element={<LottoPage />} />
          <Route path="admin" element={<ProtectedRoute requireAdmin><Outlet /></ProtectedRoute>}>
            <Route index element={<RedirectOldPage />} />
            <Route path="management" element={<AdminPage section="management" />} />
            <Route path="connections" element={<AdminPage section="connections" />} />
            <Route path="telegram" element={<AdminPage section="telegram" />} />
            <Route path="links" element={<AdminPage section="links" />} />
            <Route path="vip" element={<BotPage section="vip" />} />
            <Route path="7tv" element={<BotPage section="seventv" />} />
          </Route>
        </Route>
        <Route path="*" element={<RedirectOldPage />} />
      </Route>
    </Routes>
  )
}
