import { NavLink, useLocation } from 'react-router-dom'

import { sectionTabs } from '@/config/nav'
import { cn } from '@/lib/cn'
import { useAuth } from '@/features/auth/context'

/**
 * Переключатель разделов для узких экранов — горизонтальная лента вместо
 * боковой панели.
 */
export function SectionBar() {
  const { pathname } = useLocation()
  const { isAdmin, isAuthenticated } = useAuth()
  const tabs = sectionTabs(pathname, isAuthenticated, isAdmin)

  return (
    <nav className="flex gap-1 overflow-x-auto border-b border-white/10 px-3 py-2 md:hidden">
      {tabs.map((tab) => (
        <NavLink
          key={tab.key}
          to={tab.to}
          className={({ isActive }) =>
            cn(
              'shrink-0 rounded-md px-3 py-1.5 text-xs uppercase tracking-wider transition-colors',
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
  )
}
