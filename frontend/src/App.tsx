import { lazy } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'

import { AppLayout } from '@/components/layout/AppLayout'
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

export default function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<Navigate to="/streams" replace />} />
        <Route path="stats/*" element={<Navigate to="/streams" replace />} />
        <Route path="games/:gameId" element={<GameDetailPage />} />
        <Route path="games" element={<StatsPage section="games" />} />
        <Route path="streams" element={<StatsPage section="streams" />} />
        <Route path="calendar" element={<StatsPage section="calendar" />} />
        <Route path="releases" element={<StatsPage section="releases" />} />
        <Route path="recommendations" element={<StatsPage section="recommendations" />} />
        <Route path="movies" element={<StatsPage section="movies" />} />
        <Route path="hltb" element={<StatsPage section="hltb" />} />
        <Route path="media" element={<Navigate to="/media/recordings" replace />} />
        <Route path="media/recordings" element={<MediaPage section="recordings" />} />
        <Route path="media/clips" element={<MediaPage section="clips" />} />
        <Route path="privacy" element={<PrivacyPage />} />
        <Route path="bot" element={<Navigate to="/bot/commands" replace />} />
        <Route path="bot/commands/:commandName" element={<BotCommandDetailPage />} />
        <Route path="bot/commands" element={<BotPage section="commands" />} />
        <Route
          path="bot/logs"
          element={
            <ProtectedRoute>
              <BotPage section="logs" />
            </ProtectedRoute>
          }
        />
        <Route
          path="bot/vip"
          element={
            <ProtectedRoute requireAdmin>
              <BotPage section="vip" />
            </ProtectedRoute>
          }
        />
        <Route
          path="bot/7tv"
          element={
            <ProtectedRoute requireAdmin>
              <BotPage section="seventv" />
            </ProtectedRoute>
          }
        />
        <Route path="events" element={<Navigate to="/events/ng2027" replace />} />
        <Route path="events/ng2027" element={<RecapPage />} />
        <Route path="interactive" element={<Navigate to="/interactive/lotto" replace />} />
        <Route path="interactive/lotto" element={<LottoPage />} />
        <Route
          path="admin"
          element={
            <ProtectedRoute requireAdmin>
              <Navigate to="/admin/management" replace />
            </ProtectedRoute>
          }
        />
        <Route
          path="admin/management"
          element={
            <ProtectedRoute requireAdmin>
              <AdminPage section="management" />
            </ProtectedRoute>
          }
        />
        <Route
          path="admin/connections"
          element={
            <ProtectedRoute requireAdmin>
              <AdminPage section="connections" />
            </ProtectedRoute>
          }
        />
        <Route
          path="admin/telegram"
          element={
            <ProtectedRoute requireAdmin>
              <AdminPage section="telegram" />
            </ProtectedRoute>
          }
        />
        <Route
          path="admin/links"
          element={
            <ProtectedRoute requireAdmin>
              <AdminPage section="links" />
            </ProtectedRoute>
          }
        />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}
