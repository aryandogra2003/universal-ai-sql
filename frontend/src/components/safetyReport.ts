import { useSystemStatus } from '../api/query'
import type { QueryResult, Step } from '../api/types'

export type State = 'pass' | 'fail' | 'pending' | 'info'
export type Check = { label: string; detail: string; state: State }

function last(steps: Step[], name: Step['name']): Step | undefined {
  for (let i = steps.length - 1; i >= 0; i--) if (steps[i].name === name) return steps[i]
  return undefined
}

function stateOf(step: Step | undefined): State {
  if (!step || step.status === 'running' || step.status === 'skipped') return 'pending'
  return step.status === 'done' ? 'pass' : 'fail'
}

/** Tables named in the validator's step detail ("Read-only, tables: a, b"). */
function tablesFrom(detail: string | null): string[] {
  const m = detail?.match(/tables:\s*(.+)$/)
  return m && m[1] !== '-' ? m[1].split(',').map((t) => t.trim()) : []
}

export type SafetyReport =
  | { kind: 'none' } // no SQL was written, so nothing touched the database
  | { kind: 'checks'; checks: Check[]; retries: number }

/**
 * The guardrails one question passed through, in the order the server applies them:
 * SQL validation, row limit, read-only execution, audit, then what the model was shown.
 * Built from the real step trace, so a failed layer shows the server's own reason.
 */
export function useSafetyReport(steps: Step[], result?: QueryResult): SafetyReport {
  const guard = useSystemStatus().data?.guardrails
  const validate = last(steps, 'validate_sql')
  const execute = last(steps, 'execute')
  const retries = steps.filter((s) => s.name === 'retry').length

  if (result !== undefined && !validate) return { kind: 'none' }

  const validation = stateOf(validate)
  const tables = tablesFrom(validate?.detail ?? null)
  const rejectedReason = result?.status === 'rejected' ? result.error : validate?.status === 'error' ? validate.detail : null
  const maxRows = guard ? guard.max_rows.toLocaleString() : 'a fixed number of'

  const checks: Check[] = [
    {
      label: 'SQL validation',
      state: rejectedReason && validation !== 'pass' ? 'fail' : validation,
      detail:
        validation === 'fail' || (rejectedReason && validation !== 'pass')
          ? (rejectedReason ?? 'Rejected')
          : tables.length
            ? `One read-only SELECT on ${tables.join(', ')}`
            : 'One read-only SELECT on known tables and columns',
    },
    {
      label: 'Row limit',
      state: validation === 'pass' ? 'pass' : 'pending',
      detail: result?.truncated ? `Stopped at ${maxRows} rows; more exist` : `At most ${maxRows} rows`,
    },
    {
      label: 'Read-only run',
      state: validation === 'fail' ? 'pending' : stateOf(execute),
      detail:
        execute?.status === 'error'
          ? (execute.detail ?? 'The database refused the query')
          : `Read-only transaction${guard ? `, ${guard.statement_timeout_s} s timeout` : ' with a timeout'}`,
    },
    {
      label: 'Audit log',
      state: validate && validate.status !== 'running' ? 'pass' : 'pending',
      detail: 'Recorded with your name and the outcome',
    },
    {
      label: 'Shared with the model',
      state: 'info',
      detail: guard?.send_rows_to_llm === false ? 'Column names and counts only' : 'Column names and a sample of rows, for the summary',
    },
  ]
  return { kind: 'checks', checks, retries }
}

/** One line for a collapsed header: "4 passed", "Blocked at SQL validation", "Checking…". */
export function summarizeSafety(report: SafetyReport): { text: string; tone: 'pass' | 'fail' | 'pending' } {
  if (report.kind === 'none') return { text: 'Nothing ran', tone: 'pass' }
  const failed = report.checks.find((c) => c.state === 'fail')
  if (failed) return { text: `Blocked at ${failed.label.toLowerCase()}`, tone: 'fail' }
  const gated = report.checks.filter((c) => c.state !== 'info')
  const passed = gated.filter((c) => c.state === 'pass').length
  if (passed < gated.length) return { text: `${passed} of ${gated.length} passed so far`, tone: 'pending' }
  return { text: `All ${gated.length} passed`, tone: 'pass' }
}
