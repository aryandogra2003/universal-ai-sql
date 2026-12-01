import { useQuery } from '@tanstack/react-query'
import { api, API_URL, isLive, USE_MOCK } from '../api/client'
import type { Health } from '../api/types'

export function HealthBadge() {
  const { data, error, isLoading } = useQuery({
    queryKey: ['health'],
    queryFn: () => api<Health>('/api/health'),
    refetchInterval: 15_000,
    retry: false,
  })

  let color = 'bg-slate-400'
  let label = 'Checking…'
  if (error) {
    color = 'bg-red-500'
    label = 'Backend offline'
  } else if (data && data.db !== 'ok') {
    color = 'bg-amber-500'
    label = 'API up · DB down'
  } else if (data) {
    color = 'bg-emerald-500'
    label = 'Backend healthy'
  }

  return (
    <div
      className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs"
      title={error ? error.message : API_URL}
    >
      <div className="flex items-center gap-2">
        <span className={`h-2 w-2 rounded-full ${isLoading ? 'animate-pulse' : ''} ${color}`} />
        <span className="font-medium">{label}</span>
      </div>
      <div className="mt-1 text-slate-500">{USE_MOCK && !isLive('/api/health') ? 'Mock mode' : API_URL}</div>
    </div>
  )
}
