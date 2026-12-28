import { NavLink, useLocation } from 'react-router-dom'

import { ChannelMenu } from '@/components/layout/ChannelMenu'
import { activeNavGroup, NAV_TABS } from '@/config/nav'
import { AuthControls } from '@/features/auth/AuthControls'
import { useAuth } from '@/features/auth/context'
import { cn } from '@/lib/cn'

/** Глобальная верхняя полоса, единая для всех страниц. */
export function TopBar() {
  const { isAdmin } = useAuth()
  const { pathname } = useLocation()
  const activeGroup = activeNavGroup(pathname)
  const tabs = NAV_TABS.filter((tab) => tab.enabled)

  return (
    <header className="sticky top-0 z-40 flex h-14 min-w-0 items-center bg-[var(--topbar-bg)] pr-1 sm:pr-4">
      {/* Левая колонка шириной с боковую панель: Tabula — по её центру. */}
      <div className="flex w-auto shrink-0 items-center justify-center px-1.5 sm:w-44 sm:px-0">
        <ChannelMenu />
      </div>

      {/* Группирующие вкладки начинаются после правой границы боковой панели. */}
      <nav className="flex min-w-0 items-center gap-0.5 overflow-x-auto pl-1 sm:gap-1 sm:pl-2">
        {tabs.map((tab) => {
          const isActive = activeGroup === tab.key
          return (
            <NavLink
              key={tab.key}
              to={tab.to}
              className={cn(
                'shrink-0 rounded-md px-2 py-2 text-xs transition-colors sm:px-3 sm:text-sm',
                isActive
                  ? 'bg-white/10 text-[var(--text)]'
                  : 'text-[var(--text-muted)] hover:text-[var(--text)]',
              )}
            >
              {tab.label}
            </NavLink>
          )
        })}
      </nav>

      <div className="ml-auto flex shrink-0 items-center gap-1 sm:gap-4">
        {isAdmin ? (
          <NavLink
            to="/tabula/admin"
            className={({ isActive }) =>
              cn(
                'rounded-md px-2 py-2 text-xs transition-colors sm:px-3 sm:text-sm',
                isActive && activeGroup !== 'bot'
                  ? 'bg-white/10 text-[var(--text)]'
                  : 'text-[var(--text-muted)] hover:text-[var(--text)]',
              )
            }
          >
            Админка
          </NavLink>
        ) : null}
        <AuthControls />
      </div>
    </header>
  )
}
