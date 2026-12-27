import { api } from '@/api/client'

export interface ChatLogItem {
  id: number
  created_at: string
  login: string
  display_name?: string | null
  message: string
}

export interface ChatLogsPage {
  items: ChatLogItem[]
  total: number
  total_all?: number | null
  limit: number
  offset: number
}

export interface ChatLogsParams {
  date: string
  user?: string
  text?: string
  limit: number
  offset: number
}

export async function listChatLogs(params: ChatLogsParams): Promise<ChatLogsPage> {
  const response = await api.get<ChatLogsPage>('/chat-logs', { params })
  return response.data
}

