import { api } from '@/api/client'
import type { components } from '@/api/schema'

type Schemas = components['schemas']

export type AdminRole = Schemas['Role']
export type AdminRoleView = Schemas['AdminRoleView']
export type AdminUser = Schemas['AdminUserView']

export async function listAdminRoles() {
  const { data } = await api.get<AdminRoleView[]>('/admin/roles')
  return data
}

export async function listAdminUsers(params: {
  q?: string
  role?: AdminRole
  limit: number
  offset: number
}) {
  const { data } = await api.get<Schemas['AdminUserPage']>('/admin/users', { params })
  return data
}

export async function updateAdminUserRole(user: AdminUser, role: AdminRole) {
  const body: Schemas['RoleChangeBody'] = { role, expected_role: user.role }
  const { data } = await api.patch<AdminUser>(`/admin/users/${user.id}/role`, body)
  return data
}
