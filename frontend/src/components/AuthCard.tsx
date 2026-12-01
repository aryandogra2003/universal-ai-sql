import type { FormEvent, ReactNode } from 'react'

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

/** Shared frame for the login and register pages. */
export function AuthCard({ title, subtitle, error, submitting, submitLabel, onSubmit, footer, children }: Props) {
  const handle = (e: FormEvent) => {
    e.preventDefault()
    onSubmit()
  }
  return (
    <div className="flex min-h-full items-center justify-center p-6">
      <div className="w-full max-w-sm">
        <div className="mb-6 text-center">
          <div className="text-lg font-bold text-blue-900">Universal AI SQL</div>
          <div className="text-xs text-slate-500">Natural language → SQL → insight</div>
        </div>
        <form onSubmit={handle} className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h1 className="text-xl font-semibold">{title}</h1>
          <p className="mt-1 text-sm text-slate-500">{subtitle}</p>
          <div className="mt-5 flex flex-col gap-4">{children}</div>
          {error && (
            <div role="alert" className="mt-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
              {error}
            </div>
          )}
          <button
            type="submit"
            disabled={submitting}
            className="mt-5 w-full rounded-md bg-blue-900 px-3 py-2 text-sm font-medium text-white hover:bg-blue-800 disabled:opacity-60"
          >
            {submitting ? 'Please wait…' : submitLabel}
          </button>
        </form>
        <div className="mt-4 text-center text-sm text-slate-600">{footer}</div>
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
      <span className="font-medium text-slate-700">{label}</span>
      <input
        type={type}
        value={value}
        required
        autoComplete={autoComplete}
        onChange={(e) => onChange(e.target.value)}
        className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-100"
      />
      {hint && <span className="mt-1 block text-xs text-slate-500">{hint}</span>}
    </label>
  )
}
