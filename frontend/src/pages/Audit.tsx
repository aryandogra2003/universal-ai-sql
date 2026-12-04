import { Fragment, useState } from 'react'
import { useAudit } from '../api/query'
import type { AuditEntry } from '../api/types'
import { EmptyState, Notice, PageHeader } from '../components/ui'
import { formatDateTime } from '../lib/format'

const DECISION_STYLES: Record<AuditEntry['decision'], string> = {
  executed: 'bg-emerald-500/15 text-emerald-400',
  rejected: 'bg-amber-500/15 text-amber-400',
  failed: 'bg-red-500/15 text-red-400',
}

/** Every SQL statement that reached the validator, newest first (admins only). */
export function Audit() {
  const [decision, setDecision] = useState('')
  const audit = useAudit(decision || undefined)
  const [open, setOpen] = useState<string | null>(null)

  return (
    <div className="max-w-6xl">
      <PageHeader
        title="Audit log"
        subtitle="Every query the assistant tried to run, and what the safety checks decided."
        actions={
          <select
            aria-label="Filter by decision"
            value={decision}
            onChange={(e) => setDecision(e.target.value)}
            className="rounded-lg border border-slate-200 bg-canvas px-2 py-1.5 text-sm"
          >
            <option value="">All decisions</option>
            <option value="executed">Executed</option>
            <option value="rejected">Rejected</option>
            <option value="failed">Failed</option>
          </select>
        }
      />
      {audit.error && <Notice tone="error">{audit.error.message}</Notice>}
      {audit.data?.length === 0 && <EmptyState title="Nothing recorded yet" />}
      {audit.data && audit.data.length > 0 && (
        <div className="overflow-x-auto rounded-2xl bg-paper shadow-[0_0_0_0.5px_rgba(255,255,255,0.08)]">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs text-slate-500">
              <tr>
                <th className="px-4 py-2 font-medium">When</th>
                <th className="px-4 py-2 font-medium">User</th>
                <th className="px-4 py-2 font-medium">Connection</th>
                <th className="px-4 py-2 font-medium">Decision</th>
                <th className="px-4 py-2 font-medium">Question</th>
                <th className="px-4 py-2 text-right font-medium">Rows</th>
                <th className="px-4 py-2 text-right font-medium">Time</th>
              </tr>
            </thead>
            <tbody>
              {audit.data.map((a) => (
                <Fragment key={a.id}>
                  <tr
                    className="cursor-pointer border-t border-slate-100 hover:bg-slate-50"
                    onClick={() => setOpen(open === a.id ? null : a.id)}
                    aria-expanded={open === a.id}
                  >
                    <td className="whitespace-nowrap px-4 py-2 text-slate-600">{formatDateTime(a.created_at)}</td>
                    <td className="whitespace-nowrap px-4 py-2">{a.user_email ?? '—'}</td>
                    <td className="whitespace-nowrap px-4 py-2">{a.connection_name}</td>
                    <td className="px-4 py-2">
                      <span className={`rounded px-1.5 py-0.5 text-xs font-medium ${DECISION_STYLES[a.decision]}`}>
                        {a.decision}
                      </span>
                    </td>
                    <td className="max-w-xs truncate px-4 py-2">{a.question}</td>
                    <td className="px-4 py-2 text-right tabular-nums">{a.row_count ?? '—'}</td>
                    <td className="px-4 py-2 text-right tabular-nums">
                      {a.duration_ms !== null ? `${a.duration_ms} ms` : '—'}
                    </td>
                  </tr>
                  {open === a.id && (
                    <tr className="bg-slate-50">
                      <td colSpan={7} className="px-4 py-3">
                        {a.reason && <div className="mb-2 text-sm text-red-400">{a.reason}</div>}
                        <pre className="overflow-x-auto rounded-md bg-slate-900 p-3 text-xs text-slate-100">{a.sql}</pre>
                        {a.request_id && (
                          <div className="mt-2 text-xs text-slate-500">
                            Request ID <code className="font-mono">{a.request_id}</code>
                          </div>
                        )}
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
