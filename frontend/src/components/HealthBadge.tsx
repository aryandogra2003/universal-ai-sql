import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { useSystemStatus } from '../api/query'
import type { Health } from '../api/types'

export function HealthBadge() {
  const { data, error, isLoading } = useQuery({
    queryKey: ['health'],
    queryFn: () => api<Health>('/api/health'),
    refetchInterval: 30_000,
    retry: false,
  })
  const status = useSystemStatus()

  let color = 'bg-slate-400'
  let label = 'Checking…'
  if (error) {
    color = 'bg-red-500'
    label = 'Server offline'
  } else if (data && data.db !== 'ok') {
    color = 'bg-amber-500'
    label = 'Database unavailable'
  } else if (data) {
    color = 'bg-emerald-500'
    label = 'All systems normal'
  }
  const providers = status.data?.llm_providers ?? []

  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs" title={error ? error.message : undefined}>
      <div className="flex items-center gap-2">
        <span className={`h-2 w-2 rounded-full ${isLoading ? 'animate-pulse' : ''} ${color}`} />
        <span className="font-medium">{label}</span>
      </div>
      {status.data && (
        <div className="mt-1 text-slate-500">
          {providers.length ? `AI: ${providers.join(' → ')}` : 'AI: not configured'}
        </div>
      )}
    </div>
  )
}
