import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useWorkspace } from '../workspace/WorkspaceContext'
import { api } from './client'
import type { Connection, ConnectionCreate, ConnectionTest, Schema, SyncResult } from './types'

// Query keys include the workspace id, so switching workspaces fetches fresh data.
const keys = {
  list: (ws: string) => ['connections', ws] as const,
  schema: (ws: string, id: string) => ['schema', ws, id] as const,
}

function useWsId(): string {
  return useWorkspace().active?.id ?? ''
}

export function useConnections() {
  const ws = useWsId()
  return useQuery({
    queryKey: keys.list(ws),
    queryFn: () => api<Connection[]>('/api/connections', {}, { workspaceId: ws }),
    enabled: Boolean(ws),
  })
}

export function useCreateConnection() {
  const ws = useWsId()
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: ConnectionCreate) =>
      api<Connection>('/api/connections', { method: 'POST', body: JSON.stringify(body) }, { workspaceId: ws }),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.list(ws) }),
  })
}

export function useTestConnection() {
  const ws = useWsId()
  return useMutation({
    mutationFn: (body: ConnectionCreate) =>
      api<ConnectionTest>('/api/connections/test', { method: 'POST', body: JSON.stringify(body) }, { workspaceId: ws }),
  })
}

export function useDeleteConnection() {
  const ws = useWsId()
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => api<void>(`/api/connections/${id}`, { method: 'DELETE' }, { workspaceId: ws }),
    onSuccess: (_, id) => {
      qc.invalidateQueries({ queryKey: keys.list(ws) })
      qc.removeQueries({ queryKey: keys.schema(ws, id) })
    },
  })
}

export function useSchema(connectionId: string | undefined) {
  const ws = useWsId()
  return useQuery({
    queryKey: keys.schema(ws, connectionId ?? ''),
    queryFn: () => api<Schema>(`/api/connections/${connectionId}/schema`, {}, { workspaceId: ws }),
    enabled: Boolean(ws && connectionId),
  })
}

export function useSyncSchema() {
  const ws = useWsId()
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (connectionId: string) =>
      api<SyncResult>(`/api/connections/${connectionId}/sync-schema`, { method: 'POST' }, { workspaceId: ws }),
    onSuccess: (_, connectionId) => {
      qc.invalidateQueries({ queryKey: keys.schema(ws, connectionId) })
      qc.invalidateQueries({ queryKey: keys.list(ws) }) // schema_synced_at changed
    },
  })
}
