import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useWorkspace } from '../workspace/WorkspaceContext'
import { api, session, wsUrl } from './client'
import { chatKeys } from './chats'
import type { AuditEntry, ChatDetail, HistoryItem, QueryResult, Step, StreamEvent, SystemStatus } from './types'

const keys = {
  history: (ws: string, connectionId?: string) => ['history', ws, connectionId ?? 'all'] as const,
  historyItem: (ws: string, id: string) => ['history-item', ws, id] as const,
  audit: (ws: string, decision?: string) => ['audit', ws, decision ?? 'all'] as const,
  status: ['system-status'] as const,
}

function useWsId(): string {
  return useWorkspace().active?.id ?? ''
}

export function useSystemStatus() {
  return useQuery({
    queryKey: keys.status,
    queryFn: () => api<SystemStatus>('/api/system/status'),
    staleTime: 5 * 60_000,
  })
}

export function useHistory(connectionId?: string) {
  const ws = useWsId()
  const qs = connectionId ? `?connection_id=${connectionId}` : ''
  return useQuery({
    queryKey: keys.history(ws, connectionId),
    queryFn: () => api<HistoryItem[]>(`/api/history${qs}`, {}, { workspaceId: ws }),
    enabled: Boolean(ws),
  })
}

export function useHistoryItem(id: string | undefined) {
  const ws = useWsId()
  return useQuery({
    queryKey: keys.historyItem(ws, id ?? ''),
    queryFn: () => api<QueryResult>(`/api/history/${id}`, {}, { workspaceId: ws }),
    enabled: Boolean(ws && id),
    staleTime: Infinity, // history entries never change
  })
}

export function useAudit(decision?: string) {
  const ws = useWsId()
  const qs = decision ? `?decision=${decision}` : ''
  return useQuery({
    queryKey: keys.audit(ws, decision),
    queryFn: () => api<AuditEntry[]>(`/api/audit${qs}`, {}, { workspaceId: ws }),
    enabled: Boolean(ws),
  })
}

export type AskState = {
  running: boolean
  steps: Step[]
  sql: string | null
  result: QueryResult | null
  error: string | null
}

const IDLE: AskState = { running: false, steps: [], sql: null, result: null, error: null }

/**
 * Ask a question over the streaming WebSocket. Steps update live as the server reports
 * them; the final result is also cached as a history item.
 */
export function useAskStream() {
  const ws = useWsId()
  const qc = useQueryClient()
  const [state, setState] = useState<AskState>(IDLE)
  const socketRef = useRef<WebSocket | null>(null)

  const close = () => {
    socketRef.current?.close()
    socketRef.current = null
  }
  useEffect(() => close, [])

  const ask = useCallback(
    (connectionId: string, question: string, sessionId?: string | null) => {
      close()
      setState({ ...IDLE, running: true })
      const params = new URLSearchParams({ token: session.getToken() ?? '', workspace_id: ws })
      const socket = new WebSocket(wsUrl(`/api/query/stream?${params}`))
      socketRef.current = socket
      let finished = false

      socket.onopen = () =>
        socket.send(JSON.stringify({ connection_id: connectionId, question, ...(sessionId ? { session_id: sessionId } : {}) }))
      socket.onmessage = (msg) => {
        const event = JSON.parse(msg.data) as StreamEvent
        if (event.type === 'result' || event.type === 'error') finished = true
        setState((s) => {
          switch (event.type) {
            case 'step': {
              // A step is sent when it starts and again when it finishes: replace the running one.
              const steps = [...s.steps]
              const last = steps.length - 1
              if (last >= 0 && steps[last].name === event.step.name && steps[last].status === 'running') {
                steps[last] = event.step
              } else {
                steps.push(event.step)
              }
              return { ...s, steps }
            }
            case 'sql':
              return { ...s, sql: event.sql }
            case 'result':
              return { ...s, running: false, result: event.result, steps: event.result.steps }
            case 'error':
              return { ...s, running: false, error: event.error }
          }
        })
        if (event.type === 'result') {
          const result = event.result
          qc.setQueryData(keys.historyItem(ws, result.id), result)
          qc.invalidateQueries({ queryKey: ['history', ws] })
          if (result.session_id) {
            // Append to the open chat right away; the refetch then confirms it.
            // A brand-new chat isn't cached yet: seed it so opening it shows this answer at once.
            const now = new Date().toISOString()
            qc.setQueryData<ChatDetail>(chatKeys.detail(ws, result.session_id), (old) =>
              !old
                ? {
                    id: result.session_id!,
                    connection_id: connectionId,
                    title: question,
                    created_at: now,
                    updated_at: now,
                    messages: [result],
                  }
                : old.messages.some((m) => m.id === result.id)
                  ? old
                  : { ...old, messages: [...old.messages, result] },
            )
            qc.invalidateQueries({ queryKey: chatKeys.all(ws) })
          }
        }
      }
      socket.onclose = () => {
        socketRef.current = null
        if (!finished) {
          setState((s) => (s.running ? { ...s, running: false, error: 'Connection to the server was lost' } : s))
        }
      }
    },
    [ws, qc],
  )

  const reset = useCallback(() => {
    close()
    setState(IDLE)
  }, [])

  return { ...state, ask, reset }
}
