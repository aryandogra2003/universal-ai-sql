import type { Step, StepName } from '../api/types'

const LABELS: Record<StepName, string> = {
  intent: 'Understand the question',
  retrieve_schema: 'Find relevant tables',
  generate_sql: 'Write SQL',
  validate_sql: 'Check SQL is safe',
  execute: 'Run query',
  interpret: 'Summarize results',
  retry: 'Fix and retry',
}

function StatusIcon({ status }: { status: Step['status'] }) {
  if (status === 'running') {
    return (
      <span
        className="block h-4 w-4 animate-spin rounded-full border-2 border-brand-100 border-t-brand-600"
        aria-label="Running"
      />
    )
  }
  const styles = {
    done: 'bg-emerald-500/10 text-emerald-400',
    error: 'bg-red-500/15 text-red-400',
    skipped: 'bg-slate-100 text-slate-500',
  }[status]
  const glyph = { done: '✓', error: '!', skipped: '–' }[status]
  return (
    <span
      className={`flex h-4 w-4 items-center justify-center rounded-full text-[10px] font-bold ${styles}`}
      aria-label={status}
    >
      {glyph}
    </span>
  )
}

/** The pipeline's steps as a vertical timeline. Retries and agent tool calls appear in order. */
export function StepTimeline({ steps }: { steps: Step[] }) {
  if (steps.length === 0) return null
  return (
    <ol className="flex flex-col gap-2" aria-label="Progress">
      {steps.map((step, i) => (
        <li key={i} className="flex items-start gap-3 text-sm">
          <span className="mt-0.5">
            <StatusIcon status={step.status} />
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex items-baseline justify-between gap-3">
              <span className={step.status === 'error' ? 'font-medium text-red-400' : step.status === 'running' ? 'font-medium text-brand-700' : 'font-medium text-ink'}>
                {LABELS[step.name] ?? step.name}
              </span>
              {step.duration_ms !== null && (
                <span className="shrink-0 text-xs tabular-nums text-slate-400">{formatMs(step.duration_ms)}</span>
              )}
            </div>
            {step.detail && (
              <div className={`mt-0.5 break-words text-xs ${step.status === 'error' ? 'text-red-400' : 'text-slate-500'}`}>
                {step.detail}
              </div>
            )}
          </div>
        </li>
      ))}
    </ol>
  )
}

function formatMs(ms: number): string {
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`
}
