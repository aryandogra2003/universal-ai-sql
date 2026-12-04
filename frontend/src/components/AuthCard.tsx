import type { FormEvent, ReactNode } from 'react'
import { Icon } from './icons'
import { Wordmark } from './Layout'

type Props = {
  title: string
  subtitle: string
  error: string | null
  submitting: boolean
  submitLabel: string
  onSubmit: () => void
  footer: ReactNode
  children: ReactNode
}

const SAMPLE_SQL = `SELECT ar.name, SUM(il.unit_price * il.quantity) AS revenue
FROM artist ar
JOIN album al ON al.artist_id = ar.artist_id
JOIN track t ON t.album_id = al.album_id
JOIN invoice_line il ON il.track_id = t.track_id
GROUP BY ar.name
ORDER BY revenue DESC
LIMIT 3`

const SAMPLE_CHECKS = ['One read-only SELECT', 'Only tables that exist', 'Row limit and timeout applied']

/** Shared frame for the login and register pages: a worked example beside the form. */
export function AuthCard({ title, subtitle, error, submitting, submitLabel, onSubmit, footer, children }: Props) {
  const handle = (e: FormEvent) => {
    e.preventDefault()
    onSubmit()
  }
  return (
    <div className="grid min-h-full lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <section className="hidden flex-col justify-between bg-paper p-12 lg:flex">
        <Wordmark />
        <div className="max-w-lg">
          <p className="text-[2rem] leading-[1.15] font-semibold tracking-[-0.025em]">
            “Which three artists earned the most?”
          </p>
          <pre className="mt-7 overflow-x-auto rounded-2xl bg-canvas p-5 font-mono text-[12.5px] leading-relaxed text-slate-800 shadow-[0_0_0_0.5px_rgba(255,255,255,0.1)]">
            {SAMPLE_SQL}
          </pre>
          <ul className="mt-5 flex flex-col gap-2 text-sm text-slate-600">
            {SAMPLE_CHECKS.map((c) => (
              <li key={c} className="flex items-center gap-2">
                <Icon name="check" className="h-4 w-4 text-emerald-400" />
                {c}
              </li>
            ))}
          </ul>
        </div>
        <p className="max-w-md text-sm text-slate-500">
          Ask your database in plain English. Every query is checked before it runs, and your data is never changed.
        </p>
      </section>

      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm">
          <div className="mb-10 lg:hidden">
            <Wordmark />
          </div>
          <form onSubmit={handle}>
            <h1 className="text-[1.75rem] leading-tight font-semibold">{title}</h1>
            <p className="mt-1.5 text-slate-600">{subtitle}</p>
            <div className="mt-8 flex flex-col gap-4">{children}</div>
            {error && (
              <div role="alert" className="mt-4 rounded-xl bg-red-500/10 px-4 py-3 text-sm text-red-400">
                {error}
              </div>
            )}
            <button
              type="submit"
              disabled={submitting}
              className="mt-7 w-full rounded-full bg-brand-600 px-4 py-2.5 text-[15px] font-medium text-on-brand transition-[background-color,transform] duration-150 hover:bg-brand-700 active:scale-[0.98] disabled:opacity-60"
            >
              {submitting ? 'Please wait' : submitLabel}
            </button>
          </form>
          <div className="mt-6 text-sm text-slate-600">{footer}</div>
        </div>
      </div>
    </div>
  )
}

type FieldProps = {
  label: string
  type?: string
  value: string
  onChange: (v: string) => void
  autoComplete?: string
  hint?: string
}

export function Field({ label, type = 'text', value, onChange, autoComplete, hint }: FieldProps) {
  return (
    <label className="block text-sm">
      <span className="font-medium text-ink">{label}</span>
      <input
        type={type}
        value={value}
        required
        autoComplete={autoComplete}
        onChange={(e) => onChange(e.target.value)}
        className="mt-1.5 block w-full rounded-xl bg-fill px-3.5 py-2.5 text-[15px] transition-shadow outline-none focus:bg-canvas focus:shadow-[0_0_0_2px_var(--color-brand-500)] focus-visible:outline-none"
      />
      {hint && <span className="mt-1.5 block text-xs text-slate-500">{hint}</span>}
    </label>
  )
}
