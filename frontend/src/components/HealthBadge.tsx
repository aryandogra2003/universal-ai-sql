import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { useSystemStatus } from '../api/query'
import type { Health } from '../api/types'

/** Server and model status, shown under the user's name in the sidebar. */
export function HealthBadge() {
  const { data, error, isLoading } = useQuery({
    queryKey: ['health'],
    queryFn: () => api<Health>('/api/health'),
    refetchInterval: 30_000,
    retry: false,
  })
  const status = useSystemStatus()

  let color = 'bg-slate-300'
  let label = 'Checking server'
  if (error) {
    color = 'bg-red-500'
    label = 'Server offline'
  } else if (data && data.db !== 'ok') {
    color = 'bg-amber-500'
    label = 'Database unavailable'
  } else if (data) {
    color = 'bg-emerald-500'
    label = 'Online'
  }
  const providers = status.data?.llm_providers ?? []
  const model = status.data ? (providers.length ? providers.join(', then ') : 'no model') : null

  return (
    <div
      className="flex items-center gap-1.5 truncate text-xs text-slate-500"
      title={error ? error.message : model ? `Model: ${model}` : undefined}
    >
      <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${isLoading ? 'animate-pulse' : ''} ${color}`} />
      <span className="truncate">
        {label}
        {model && !error && `, ${model}`}
      </span>
    </div>
  )
}
