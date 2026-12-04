import { Icon } from './icons'
import type { SafetyReport, State } from './safetyReport'

export function SafetyChecksList({ report }: { report: SafetyReport }) {
  if (report.kind === 'none') {
    return <p className="text-sm text-slate-600">No SQL was written for this question, so nothing ran against your database.</p>
  }
  return (
    <>
      {report.retries > 0 && (
        <p className="mb-3 text-xs text-amber-400">
          The first {report.retries === 1 ? 'attempt was' : `${report.retries} attempts were`} rejected and corrected
          automatically.
        </p>
      )}
      <ul className="flex flex-col gap-3">
        {report.checks.map((c) => (
          <li key={c.label} className="grid grid-cols-[1.25rem_1fr] gap-x-2">
            <Mark state={c.state} />
            <span className={`text-sm font-medium ${c.state === 'fail' ? 'text-red-400' : 'text-ink'}`}>{c.label}</span>
            <span
              className={`col-start-2 text-xs leading-relaxed break-words ${
                c.state === 'fail' ? 'text-red-400' : c.state === 'pending' ? 'text-slate-400' : 'text-slate-600'
              }`}
            >
              {c.detail}
            </span>
          </li>
        ))}
      </ul>
    </>
  )
}

function Mark({ state }: { state: State }) {
  const map = {
    pass: { name: 'check', cls: 'text-emerald-400', label: 'Passed' },
    fail: { name: 'cross', cls: 'text-red-400', label: 'Failed' },
    pending: { name: 'dash', cls: 'text-slate-300', label: 'Not reached' },
    info: { name: 'dash', cls: 'text-brand-500', label: 'Information' },
  } as const
  const m = map[state]
  return (
    <span className="mt-0.5" role="img" aria-label={m.label}>
      <Icon name={m.name} className={`h-4 w-4 ${m.cls}`} />
    </span>
  )
}
