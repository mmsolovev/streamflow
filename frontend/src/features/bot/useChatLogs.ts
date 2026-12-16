import { useQuery } from '@tanstack/react-query'

import { listChatLogs } from '@/features/bot/logsApi'
import type { ChatLogsParams } from '@/features/bot/logsApi'

export function useChatLogs(params: ChatLogsParams, enabled = true) {
  return useQuery({
    queryKey: ['chat-logs', params],
    queryFn: () => listChatLogs(params),
    enabled,
    placeholderData: (previous) => previous,
  })
}

