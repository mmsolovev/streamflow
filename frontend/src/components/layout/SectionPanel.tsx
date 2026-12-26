import { NavLink, useLocation } from 'react-router-dom'

import { ChannelAvatar } from '@/components/layout/ChannelAvatar'
import { BOT_TABS, EVENT_TABS, INTERACTIVE_TABS, MEDIA_TABS, STATS_TABS } from '@/config/nav'
import { cn } from '@/lib/cn'
import { useAuth } from '@/features/auth/context'

/** Левая панель вкладки (на узких экранах скрывается). */
export function SectionPanel() {
  const location = useLocation()
  const isBot = location.pathname.startsWith('/bot')
  const isMedia = location.pathname.startsWith('/media')
  const { isAdmin, isAuthenticated } = useAuth()
  const isEvent = location.pathname.startsWith('/events')
  const interactive = location.pathname.startsWith('/interactive')
  const tabs = (interactive ? INTERACTIVE_TABS : isBot ? BOT_TABS : isMedia ? MEDIA_TABS : isEvent ? EVENT_TABS : STATS_TABS).filter(
    (tab) =>
      (!['vip', 'seventv'].includes(tab.key) || isAdmin) &&
      (tab.key !== 'logs' || isAuthenticated),
  )

  return (
    <aside className="hidden w-44 shrink-0 flex-col border-r md:flex [border-color:color-mix(in_srgb,var(--accent)_20%,transparent)]">
      <div>
        {/* Аватар канала — из profile_image_url (Twitch CDN). */}
        <ChannelAvatar />
        {/* Список навигации — фиксируется при прокрутке и отступает от аватара. */}
        <nav className="sticky top-14 flex flex-col gap-1 p-3">
          {tabs.map((tab) => (
            <NavLink
              key={tab.key}
              to={tab.to}
              className={({ isActive }) =>
                cn(
                  'rounded-md px-3 py-2 text-sm uppercase tracking-wider transition-colors',
                  (tab as any).noUppercase && 'normal-case',
                  isActive
                    ? 'text-[var(--accent)] [background:color-mix(in_srgb,var(--accent)_15%,transparent)]'
                    : 'text-[var(--text)] hover:opacity-80',
                )
              }
            >
              {tab.label}
            </NavLink>
          ))}
        </nav>
      </div>

      {/* Юридическая ссылка — в левом нижнем углу панели. */}
      <div className="sticky bottom-0 mt-auto bg-[var(--section-bg)] p-3">
        <NavLink
          to="/privacy"
          className={({ isActive }) =>
            cn(
              'block text-xs leading-snug transition-colors',
              isActive
                ? 'text-[var(--accent)]'
                : 'text-[var(--text-muted)] hover:text-[var(--text)]',
            )
          }
        >
          Политика конфиденциальности
        </NavLink>
      </div>
    </aside>
  )
}
