import { Link, useSearchParams } from 'react-router-dom'
import { useConnections } from '../api/connections'
import { useHistory, useHistoryItem } from '../api/query'
import type { HistoryItem } from '../api/types'
import { ResultView } from '../components/ResultView'
import { EmptyState, Notice, PageHeader } from '../components/ui'
import { formatDateTime } from '../lib/format'

const STATUS_STYLES: Record<HistoryItem['status'], string> = {
  success: 'bg-emerald-500/15 text-emerald-400',
  clarification: 'bg-brand-100 text-brand-800',
  rejected: 'bg-amber-500/15 text-amber-400',
  error: 'bg-red-500/15 text-red-400',
}

function StatusBadge({ status }: { status: HistoryItem['status'] }) {
  return <span className={`rounded px-1.5 py-0.5 text-xs font-medium ${STATUS_STYLES[status]}`}>{status}</span>
}

export function History() {
  const [params, setParams] = useSearchParams()
  const connections = useConnections()
  const connectionFilter = params.get('connection') ?? undefined
  const history = useHistory(connectionFilter)
  const selectedId = params.get('id') ?? undefined
  const selected = useHistoryItem(selectedId)
  const names = new Map(connections.data?.map((c) => [c.id, c.name]))
  const selectedItem = history.data?.find((h) => h.id === selectedId)

  const set = (key: string, value: string | null) => {
    const p = new URLSearchParams(params)
    if (value) p.set(key, value)
    else p.delete(key)
    setParams(p, { replace: true })
  }

  return (
    <div className="max-w-6xl">
      <PageHeader
        title="Query log"
        subtitle="Every question asked in this workspace. Your own conversations are under Chats in the sidebar."
        actions={
          <select
            aria-label="Filter by connection"
            value={connectionFilter ?? ''}
            onChange={(e) => set('connection', e.target.value || null)}
            className="rounded-lg border border-slate-200 bg-canvas px-2 py-1.5 text-sm"
          >
            <option value="">All connections</option>
            {connections.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        }
      />

      {history.error && <Notice tone="error">{history.error.message}</Notice>}
      {history.data?.length === 0 && (
        <EmptyState title="No questions yet">
          <Link to="/ask" className="font-medium text-brand-800 hover:underline">
            Ask your first question
          </Link>
        </EmptyState>
      )}

      {history.data && history.data.length > 0 && (
        <div className="grid gap-4 lg:grid-cols-[22rem_1fr]">
          <ul className="flex max-h-[75vh] flex-col overflow-auto rounded-2xl bg-paper shadow-[0_0_0_0.5px_rgba(255,255,255,0.08)]">
            {history.data.map((h) => (
              <li key={h.id} className="border-b border-slate-100 last:border-0">
                <button
                  onClick={() => set('id', h.id)}
                  className={`w-full px-4 py-3 text-left ${h.id === selectedId ? 'bg-brand-50' : 'hover:bg-slate-50'}`}
                >
                  <div className="line-clamp-2 text-sm text-ink">{h.question}</div>
                  <div className="mt-1 flex items-center gap-2 text-xs text-slate-500">
                    <StatusBadge status={h.status} />
                    <span className="truncate">{names.get(h.connection_id) ?? 'deleted connection'}</span>
                    <span className="ml-auto shrink-0">{formatDateTime(h.created_at)}</span>
                  </div>
                </button>
              </li>
            ))}
          </ul>

          <section className="min-w-0">
            {!selectedId && <EmptyState title="Select a question to see its answer" />}
            {selected.isPending && selectedId && <div className="text-sm text-slate-500">Loading…</div>}
            {selected.error && <Notice tone="error">{selected.error.message}</Notice>}
            {selected.data && (
              <>
                <div className="mb-4 flex items-start justify-between gap-4">
                  <h2 className="text-lg font-medium">{selected.data.question}</h2>
                  {selectedItem && (
                    <div className="flex shrink-0 gap-2">
                      {selectedItem.session_id && (
                        <Link
                          to={`/ask?connection=${selectedItem.connection_id}&chat=${selectedItem.session_id}`}
                          className="rounded-lg border border-slate-200 bg-canvas px-3 py-1.5 text-sm font-medium hover:bg-slate-50"
                        >
                          Open chat
                        </Link>
                      )}
                      <Link
                        to={`/ask?connection=${selectedItem.connection_id}&q=${encodeURIComponent(selected.data.question)}`}
                        className="rounded-lg border border-slate-200 bg-canvas px-3 py-1.5 text-sm font-medium hover:bg-slate-50"
                      >
                        Ask again
                      </Link>
                    </div>
                  )}
                </div>
                <ResultView result={selected.data} />
              </>
            )}
          </section>
        </div>
      )}
    </div>
  )
}
