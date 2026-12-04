import { useState, type ReactNode } from 'react'
import type { QueryResult, Step } from '../api/types'
import { ResultChart } from './Chart'
import { Icon } from './icons'
import { SafetyChecksList } from './SafetyChecks'
import { summarizeSafety, useSafetyReport } from './safetyReport'
import { StepTimeline } from './StepTimeline'
import { Button, Notice } from './ui'

const PAGE = 100

/** The answer itself: what it says, a chart if one helps, and the rows. */
export function AnswerBody({ result }: { result: QueryResult }) {
  const ok = result.status === 'success'
  // Same conditions under which ResultChart renders, so no empty column is left behind.
  const hasChart = Boolean(result.chart && result.chart.type !== 'none' && result.rows.length >= 2)
  return (
    <div className="flex min-w-0 flex-col gap-5">
      <Outcome result={result} />
      {ok && (
        // Wide enough (container query), chart and rows sit side by side instead of stacking.
        <div className="@container">
          <div className="grid grid-cols-1 items-start gap-5 @4xl:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
            {hasChart && <ResultChart spec={result.chart!} columns={result.columns} rows={result.rows} />}
            <div className={hasChart ? '' : '@4xl:col-span-2'}>
              <ResultTable result={result} />
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

/** Answer followed by the collapsed evidence behind it. Used in History. */
export function ResultView({ result }: { result: QueryResult }) {
  return (
    <div className="flex flex-col gap-5">
      <AnswerBody result={result} />
      <Verification steps={result.steps} sql={result.sql} result={result} />
    </div>
  )
}

/**
 * How the answer was produced, closed by default: safety checks, the SQL, the step trace.
 * While a question is running, pass the live steps and SQL and leave `result` undefined.
 */
export function Verification({ steps, sql, result }: { steps: Step[]; sql: string | null; result?: QueryResult }) {
  const report = useSafetyReport(steps, result)
  const safety = summarizeSafety(report)
  const live = result === undefined
  return (
    // An inset grouped list: one rounded surface, hairlines between rows.
    <div className="divide-y divide-white/[0.06] overflow-hidden rounded-2xl bg-paper">
      <Disclosure
        title="Safety checks"
        meta={
          <span
            className={`flex items-center gap-1.5 ${
              safety.tone === 'fail' ? 'text-red-400' : safety.tone === 'pending' ? 'text-slate-500' : 'text-emerald-400'
            }`}
          >
            <Icon name={safety.tone === 'fail' ? 'cross' : safety.tone === 'pending' ? 'dash' : 'check'} className="h-3.5 w-3.5" />
            {safety.text}
          </span>
        }
      >
        <SafetyChecksList report={report} />
      </Disclosure>
      {sql && (
        <Disclosure title="SQL" meta={live ? 'Being checked' : sqlMeta(sql)}>
          <SqlBlock sql={sql} live={live} />
        </Disclosure>
      )}
      {steps.length > 0 && (
        <Disclosure title="Steps" meta={result ? formatUsage(result) : `${steps.length} so far`}>
          <StepTimeline steps={steps} />
        </Disclosure>
      )}
    </div>
  )
}

function Disclosure({ title, meta, children }: { title: string; meta: ReactNode; children: ReactNode }) {
  return (
    <details className="disclosure group">
      <summary className="flex cursor-pointer list-none items-center gap-2.5 px-4 py-3 text-sm select-none transition-colors hover:bg-white/[0.03] active:bg-white/[0.05] [&::-webkit-details-marker]:hidden">
        <span className="font-medium text-ink">{title}</span>
        <span className="ml-auto min-w-0 truncate text-[13px] text-slate-500">{meta}</span>
        <Icon
          name="chevron"
          className="h-4 w-4 shrink-0 text-slate-400 transition-transform duration-300 ease-fluid group-open:rotate-90"
        />
      </summary>
      <div className="px-4 pt-1 pb-4">{children}</div>
    </details>
  )
}

function sqlMeta(sql: string): string {
  const lines = sql.trim().split(/\r?\n/).length
  return `${lines} line${lines === 1 ? '' : 's'}`
}

function Outcome({ result }: { result: QueryResult }) {
  switch (result.status) {
    case 'success':
      return (
        <p className="max-w-[70ch] text-[17px] leading-[1.6] text-ink">
          {result.summary ?? `Returned ${result.row_count} rows.`}
        </p>
      )
    case 'clarification':
      return <Notice tone="info">{result.clarification ?? 'Could you rephrase the question?'}</Notice>
    case 'rejected':
      // No SQL means the request itself was refused (e.g. "delete ..."); otherwise the validator blocked the SQL.
      return (
        <Notice tone="error">
          {result.sql && <span className="font-medium">This query was blocked before it ran. </span>}
          {result.error ?? 'It did not pass the safety checks.'}
        </Notice>
      )
    default:
      return <Notice tone="error">{result.error ?? 'The question could not be answered.'}</Notice>
  }
}

export function SqlBlock({ sql, live = false }: { sql: string; live?: boolean }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    await navigator.clipboard.writeText(sql)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  return (
    <section aria-label="SQL" className="overflow-hidden rounded-xl bg-canvas shadow-[0_0_0_0.5px_rgba(255,255,255,0.1)]">
      <div className="flex items-center justify-between py-1.5 pr-1.5 pl-3.5 text-xs text-slate-500">
        <span>{live ? 'Being checked' : 'Ran read-only'}</span>
        <button
          onClick={copy}
          className="flex items-center gap-1 rounded-md px-2 py-1 transition-[background-color,transform] hover:bg-fill hover:text-ink active:scale-[0.96]"
        >
          <Icon name={copied ? 'check' : 'copy'} className="h-3.5 w-3.5" />
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre className="max-h-80 overflow-auto px-3.5 pt-0.5 pb-3.5 font-mono text-[12.5px] leading-relaxed text-slate-800">
        <code>{sql}</code>
      </pre>
    </section>
  )
}

function ResultTable({ result }: { result: QueryResult }) {
  const [shown, setShown] = useState(PAGE)
  if (result.columns.length === 0) return null
  const rows = result.rows.slice(0, shown)
  // Numbers align right, and so do their headers.
  const numeric = result.columns.map((_, j) => {
    const values = result.rows.slice(0, 50).map((r) => r[j]).filter((v) => v !== null && v !== undefined)
    return values.length > 0 && values.every((v) => typeof v === 'number')
  })

  return (
    <section aria-label="Rows" className="overflow-hidden rounded-2xl bg-paper shadow-[0_0_0_0.5px_rgba(255,255,255,0.08)]">
      <div className="flex items-center justify-between gap-3 py-1.5 pr-1.5 pl-4">
        <span className="text-[13px] text-slate-500">
          {result.row_count.toLocaleString()} row{result.row_count === 1 ? '' : 's'}
          {result.truncated && <span className="text-amber-400"> (row limit reached, more exist)</span>}
        </span>
        <Button variant="ghost" onClick={() => downloadCsv(result)}>
          <Icon name="download" className="h-4 w-4" />
          Download CSV
        </Button>
      </div>
      <div className="max-h-[28rem] overflow-auto">
        <table className="w-full text-left text-sm">
          <thead className="sticky top-0 bg-fill/70 text-xs text-slate-500 backdrop-blur">
            <tr>
              {result.columns.map((c, i) => (
                <th
                  key={i}
                  className={`px-4 py-2 font-mono font-normal whitespace-nowrap ${numeric[i] ? 'text-right' : ''}`}
                >
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i} className="border-t border-white/[0.05] first:border-t-0 hover:bg-white/[0.02]">
                {row.map((cell, j) => (
                  <td
                    key={j}
                    className={`px-4 py-2 whitespace-nowrap ${numeric[j] ? 'text-right tabular-nums' : ''}`}
                  >
                    {cell === null ? <span className="text-slate-400">null</span> : String(cell)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {result.rows.length > shown && (
        <div className="border-t border-white/[0.05] p-2 text-center">
          <Button variant="ghost" onClick={() => setShown((n) => n + PAGE)}>
            Show {Math.min(PAGE, result.rows.length - shown)} more of {result.rows.length - shown}
          </Button>
        </div>
      )}
    </section>
  )
}

function downloadCsv(result: QueryResult) {
  const escape = (v: unknown) => {
    const s = v === null || v === undefined ? '' : String(v)
    return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
  }
  const lines = [result.columns.map(escape).join(','), ...result.rows.map((r) => r.map(escape).join(','))]
  const blob = new Blob([lines.join('\r\n')], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${result.question.slice(0, 40).replace(/[^\w]+/g, '_') || 'results'}.csv`
  a.click()
  URL.revokeObjectURL(url)
}

function formatUsage(result: QueryResult): string {
  const secs = (result.usage.latency_ms / 1000).toFixed(1)
  const tokens = result.usage.prompt_tokens + result.usage.completion_tokens
  return `${secs} s, ${tokens.toLocaleString()} tokens`
}
