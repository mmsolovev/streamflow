import { UserName } from '@/components/entity/UserName'
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Minus } from 'lucide-react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/ui/ConfirmDialog'
import { ErrorState } from '@/components/ui/ErrorState'
import { Pagination } from '@/components/ui/Pagination'
import { SearchInput } from '@/components/ui/SearchInput'
import { useAuth } from '@/features/auth/context'
import { useDebouncedValue } from '@/hooks/useDebouncedValue'
import { formatNumber } from '@/lib/format'
import {
  listAdminRoles,
  listAdminUsers,
  updateAdminUserRole,
  type AdminRole,
  type AdminRoleView,
  type AdminUser,
} from './api'

const PAGE_SIZE = 25
const ROLE_NAMES: Record<AdminRole, string> = {
  owner: 'Владелец',
  streamer: 'Стример',
  admin: 'Администратор',
  editor: 'Редактор',
  user: 'Пользователь',
}
const CAPABILITY_NAMES: Record<AdminRoleView['capabilities'][number], string> = {
  recommend: 'Предлагать игры и голосовать',
  edit_tables: 'Редактировать таблицы',
  admin_commands: 'Открывать админку и использовать админ-команды бота',
  manage_editors: 'Назначать и снимать роль редактора',
  host_lotto: 'Проводить лотерею',
  manage_staff: 'Назначать и снимать роли стримера и администратора',
  manage_service_ban: 'Управлять ограничениями сайта',
}

const PANEL = 'min-w-0 rounded-lg border border-white/10 bg-[var(--card-bg)]'
const SELECT = 'min-w-0 rounded-md border border-white/15 bg-[var(--card-bg)] px-2.5 py-1.5 text-sm text-[var(--text)] focus:border-[var(--accent)]'

function userName(user: AdminUser) {
  return user.display_name || user.login || `Пользователь #${user.id}`
}

function RoleMatrix({ roles }: { roles: AdminRoleView[] }) {
  const capabilities = Array.from(new Set(roles.flatMap((role) => role.capabilities)))

  return (
    <>
      <div className="hidden overflow-x-auto lg:block">
        <table className="w-full min-w-[39rem] text-sm">
          <thead className="border-b border-white/10 bg-white/[0.03] text-[var(--text-muted)]">
            <tr>
              <th scope="col" className="px-4 py-2.5 text-left font-medium">Возможность</th>
              {roles.map(({ role }) => (
                <th key={role} scope="col" className="px-2 py-2.5 text-center font-medium">
                  {ROLE_NAMES[role]}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-white/5">
            {capabilities.map((capability) => (
              <tr key={capability}>
                <th scope="row" className="px-4 py-2 text-left font-normal">
                  {CAPABILITY_NAMES[capability]}
                </th>
                {roles.map(({ role, capabilities: granted }) => (
                  <td key={role} className="px-2 py-2 text-center">
                    {granted.includes(capability) ? (
                      <>
                        <Check aria-hidden className="mx-auto h-4 w-4 text-[var(--accent)]" />
                        <span className="sr-only">Доступно</span>
                      </>
                    ) : (
                      <>
                        <Minus aria-hidden className="mx-auto h-4 w-4 text-[var(--text-muted)]" />
                        <span className="sr-only">Недоступно</span>
                      </>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="divide-y divide-white/10 border-t border-white/10 lg:hidden">
        {roles.map(({ role, capabilities: granted }, index) => (
          <details key={role} open={index === 0}>
            <summary className="cursor-pointer px-4 py-3 text-sm font-medium text-[var(--text)]">
              {ROLE_NAMES[role]}
            </summary>
            <ul className="space-y-1.5 px-4 pb-3 text-sm">
              {granted.map((capability) => (
                <li key={capability} className="flex items-start gap-2">
                  <Check aria-hidden className="mt-0.5 h-4 w-4 shrink-0 text-[var(--accent)]" />
                  {CAPABILITY_NAMES[capability]}
                </li>
              ))}
            </ul>
          </details>
        ))}
      </div>
      <p className="border-t border-white/10 px-4 py-3 text-xs text-[var(--text-muted)]">
        В таблице показаны права роли. Ограничения аккаунта могут влиять на доступ.
      </p>
    </>
  )
}

export function ManagementPanel() {
  const { user: actor } = useAuth()
  const queryClient = useQueryClient()
  const [search, setSearch] = useState('')
  const [roleFilter, setRoleFilter] = useState<AdminRole | ''>('')
  const [offset, setOffset] = useState(0)
  const [pending, setPending] = useState<{ user: AdminUser; role: AdminRole } | null>(null)
  const term = useDebouncedValue(search.trim().replace(/^@/, '').slice(0, 64))

  const roles = useQuery({
    queryKey: ['admin', 'roles', actor?.id, actor?.role],
    queryFn: listAdminRoles,
  })
  const usersKey = ['admin', 'users', actor?.id, actor?.role] as const
  const users = useQuery({
    queryKey: [...usersKey, term, roleFilter, offset],
    queryFn: () =>
      listAdminUsers({ q: term || undefined, role: roleFilter || undefined, limit: PAGE_SIZE, offset }),
  })
  const change = useMutation({
    mutationFn: ({ user, role }: NonNullable<typeof pending>) => updateAdminUserRole(user, role),
    onSuccess: (updated) => {
      toast.success(`Роль пользователя «${userName(updated)}» изменена.`)
      if (roleFilter && updated.role !== roleFilter && users.data?.items.length === 1) {
        setOffset(Math.max(0, offset - PAGE_SIZE))
      }
      setPending(null)
      return queryClient.invalidateQueries({ queryKey: usersKey })
    },
    onError: (error) => {
      toast.error(error.message)
      setPending(null)
      return queryClient.invalidateQueries({ queryKey: usersKey })
    },
  })

  return (
    <div className="grid min-w-0 gap-5 p-3 sm:p-6">
      <section className={PANEL} aria-labelledby="roles-heading">
        <h2 id="roles-heading" className="px-4 py-3 font-medium text-[var(--text)]">Роли и доступ</h2>
        {roles.isError ? (
          <ErrorState error={roles.error} onRetry={() => void roles.refetch()} />
        ) : roles.data ? (
          <RoleMatrix roles={roles.data} />
        ) : (
          <p role="status" className="px-4 pb-4 text-sm text-[var(--text-muted)]">Загрузка ролей…</p>
        )}
      </section>

      <section className={PANEL} aria-labelledby="users-heading">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 px-4 py-3">
          <div>
            <h2 id="users-heading" className="font-medium text-[var(--text)]">Пользователи</h2>
            {users.data ? (
              <p className="mt-0.5 text-xs text-[var(--text-muted)]">
                Найдено {formatNumber(users.data.total)}
              </p>
            ) : null}
          </div>
          <div className="flex flex-wrap gap-2">
            <SearchInput
              value={search}
              onChange={(value) => {
                setSearch(value)
                setOffset(0)
              }}
              placeholder="Имя, логин или ID Twitch"
            />
            <select
              aria-label="Фильтр по роли"
              value={roleFilter}
              className={SELECT}
              onChange={(event) => {
                setRoleFilter(event.target.value as AdminRole | '')
                setOffset(0)
              }}
            >
              <option value="">Все роли</option>
              {roles.data?.map(({ role }) => <option key={role} value={role}>{ROLE_NAMES[role]}</option>)}
            </select>
          </div>
        </header>
        {users.isError ? (
          <ErrorState error={users.error} onRetry={() => void users.refetch()} />
        ) : !users.data ? (
          <p role="status" className="px-4 py-5 text-sm text-[var(--text-muted)]">Загрузка пользователей…</p>
        ) : users.data.items.length === 0 ? (
          <p className="px-4 py-5 text-sm text-[var(--text-muted)]">Пользователи не найдены.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[25rem] text-left text-sm">
              <thead className="bg-white/[0.03] text-[var(--text-muted)]">
                <tr>
                  <th scope="col" className="px-4 py-2.5 font-medium">Пользователь</th>
                  <th scope="col" className="px-4 py-2.5 font-medium">Роль</th>
                  <th scope="col" className="px-4 py-2.5 font-medium">Изменение роли</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {users.data.items.map((user) => (
                  <tr key={user.id}>
                    <td className="px-4 py-2">
                      <div className="break-all font-medium text-[var(--text)]"><UserName login={user.login}>{userName(user)}</UserName></div>
                      {user.login ? (
                        <a
                          className="text-xs text-[var(--text-muted)] hover:text-[var(--accent)]"
                          href={`https://www.twitch.tv/${encodeURIComponent(user.login)}`}
                          target="_blank"
                          rel="noreferrer"
                        >
                          @<UserName login={user.login}>{user.login}</UserName>
                        </a>
                      ) : null}
                      <div className="flex flex-wrap gap-x-2 text-xs text-amber-300">
                        {user.is_twitch_banned ? <span>Бан в чате</span> : null}
                        {user.is_service_banned ? <span>Ограничен на сайте</span> : null}
                      </div>
                    </td>
                    <td className="px-4 py-2">
                      <span className="rounded-full bg-white/[0.06] px-2.5 py-1 text-xs">
                        {ROLE_NAMES[user.role]}
                      </span>
                    </td>
                    <td className="px-4 py-2">
                      {user.assignable_roles.length ? (
                        <select
                          aria-label={`Изменить роль: ${userName(user)}`}
                          value=""
                          className={SELECT}
                          disabled={change.isPending || users.isFetching}
                          onChange={(event) => {
                            const role = user.assignable_roles.find((option) => option === event.target.value)
                            if (role) setPending({ user, role })
                          }}
                        >
                          <option value="" disabled>Выбрать роль</option>
                          {user.assignable_roles.map((role) => (
                            <option key={role} value={role}>{ROLE_NAMES[role]}</option>
                          ))}
                        </select>
                      ) : (
                        <span className="text-xs text-[var(--text-muted)]">Недоступно</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {users.data ? (
          <Pagination total={users.data.total} limit={PAGE_SIZE} offset={offset} onChange={setOffset} />
        ) : null}
      </section>

      {pending ? (
        <ConfirmDialog
          open
          title="Изменить роль?"
          message={<>Для «<UserName login={pending.user.login}>{userName(pending.user)}</UserName>» роль «{ROLE_NAMES[pending.user.role]}» сменится на «{ROLE_NAMES[pending.role]}». Пользователю потребуется снова войти на сайт.</>}
          confirmLabel="Изменить роль"
          busy={change.isPending}
          onConfirm={() => change.mutate(pending)}
          onCancel={() => {
            if (!change.isPending) setPending(null)
          }}
        />
      ) : null}
    </div>
  )
}
