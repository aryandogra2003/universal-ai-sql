import { useState } from 'react'
import type { QueryResult } from '../api/types'
import { ResultChart } from './Chart'
import { StepTimeline } from './StepTimeline'
import { Button, Notice } from './ui'

const PAGE = 100

/** Everything about one answered question: summary, chart, table, SQL, and the step trace. */
export function ResultView({ result }: { result: QueryResult }) {
  return (
    <div className="flex flex-col gap-4">
      <Outcome result={result} />
      {result.status === 'success' && result.chart && (
        <ResultChart spec={result.chart} columns={result.columns} rows={result.rows} />
      )}
      {result.status === 'success' && <ResultTable result={result} />}
      {result.sql && <SqlBlock sql={result.sql} />}
      <details className="rounded-xl border border-slate-200 bg-white p-4">
        <summary className="cursor-pointer text-sm font-medium text-slate-700">
          How this was answered · {result.steps.length} step{result.steps.length === 1 ? '' : 's'} · {formatUsage(result)}
        </summary>
        <div className="mt-4">
          <StepTimeline steps={result.steps} />
        </div>
      </details>
    </div>
  )
}

function Outcome({ result }: { result: QueryResult }) {
  switch (result.status) {
    case 'success':
      return (
        <div className="rounded-xl border border-blue-100 bg-blue-50/60 p-4 text-slate-800">
          {result.summary ?? `Returned ${result.row_count} rows.`}
        </div>
      )
    case 'clarification':
      return <Notice tone="info">{result.clarification ?? 'Could you rephrase the question?'}</Notice>
    case 'rejected':
      return <Notice tone="error">{result.error ?? 'The generated query was rejected by the safety checks.'}</Notice>
    default:
      return <Notice tone="error">{result.error ?? 'Something went wrong.'}</Notice>
  }
}

export function SqlBlock({ sql }: { sql: string }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    await navigator.clipboard.writeText(sql)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  return (
    <div className="overflow-hidden rounded-xl border border-slate-200 bg-slate-900">
      <div className="flex items-center justify-between border-b border-slate-700 px-4 py-2">
        <span className="text-xs font-medium uppercase tracking-wide text-slate-400">SQL</span>
        <button onClick={copy} className="text-xs font-medium text-slate-300 hover:text-white">
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre className="overflow-x-auto p-4 text-sm leading-relaxed text-slate-100">
        <code>{sql}</code>
      </pre>
    </div>
  )
}

function ResultTable({ result }: { result: QueryResult }) {
  const [shown, setShown] = useState(PAGE)
  if (result.columns.length === 0) return null
  const rows = result.rows.slice(0, shown)

  return (
    <div className="rounded-xl border border-slate-200 bg-white">
      <div className="flex items-center justify-between border-b border-slate-200 px-4 py-2">
        <span className="text-sm text-slate-600">
          {result.row_count} row{result.row_count === 1 ? '' : 's'}
          {result.truncated && ' (limit reached; more rows exist)'}
        </span>
        <Button variant="ghost" onClick={() => downloadCsv(result)}>
          Download CSV
        </Button>
      </div>
      <div className="max-h-[28rem] overflow-auto">
        <table className="w-full text-left text-sm">
          <thead className="sticky top-0 bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
            <tr>
              {result.columns.map((c, i) => (
                <th key={i} className="whitespace-nowrap px-4 py-2 font-medium">
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i} className="border-t border-slate-100">
                {row.map((cell, j) => (
                  <td
                    key={j}
                    className={`whitespace-nowrap px-4 py-1.5 ${typeof cell === 'number' ? 'text-right tabular-nums' : ''}`}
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
        <div className="border-t border-slate-200 p-2 text-center">
          <Button variant="ghost" onClick={() => setShown((n) => n + PAGE)}>
            Show more ({result.rows.length - shown} remaining)
          </Button>
        </div>
      )}
    </div>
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
  return `${secs} s · ${tokens.toLocaleString()} tokens`
}
