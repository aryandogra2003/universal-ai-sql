import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useWorkspace } from '../workspace/WorkspaceContext'
import { api } from './client'
import type { Chat, ChatDetail } from './types'

export const chatKeys = {
  all: (ws: string) => ['chats', ws] as const,
  list: (ws: string, connectionId?: string) => ['chats', ws, 'list', connectionId ?? 'all'] as const,
  detail: (ws: string, id: string) => ['chats', ws, 'detail', id] as const,
}

function useWsId(): string {
  return useWorkspace().active?.id ?? ''
}

/** Your own chats in this workspace, most recently used first. */
export function useChats(connectionId?: string) {
  const ws = useWsId()
  const qs = connectionId ? `?connection_id=${connectionId}` : ''
  return useQuery({
    queryKey: chatKeys.list(ws, connectionId),
    queryFn: () => api<Chat[]>(`/api/chats${qs}`, {}, { workspaceId: ws }),
    enabled: Boolean(ws),
  })
}

export function useChat(id: string | null | undefined) {
  const ws = useWsId()
  return useQuery({
    queryKey: chatKeys.detail(ws, id ?? ''),
    queryFn: () => api<ChatDetail>(`/api/chats/${id}`, {}, { workspaceId: ws }),
    enabled: Boolean(ws && id),
  })
}

export function useRenameChat() {
  const ws = useWsId()
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) =>
      api<Chat>(`/api/chats/${id}`, { method: 'PATCH', body: JSON.stringify({ title }) }, { workspaceId: ws }),
    onSuccess: () => qc.invalidateQueries({ queryKey: chatKeys.all(ws) }),
  })
}

export function useDeleteChat() {
  const ws = useWsId()
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => api<void>(`/api/chats/${id}`, { method: 'DELETE' }, { workspaceId: ws }),
    onSuccess: (_, id) => {
      qc.removeQueries({ queryKey: chatKeys.detail(ws, id) })
      qc.invalidateQueries({ queryKey: chatKeys.all(ws) })
      qc.invalidateQueries({ queryKey: ['history', ws] })
    },
  })
}
