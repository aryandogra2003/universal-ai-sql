import type { Step, StepName } from '../api/types'

type MarkState = 'idle' | 'working' | 'error'

/**
 * The assistant's mark: a point orbiting a core, "an agent working over your data".
 * While working, a light sweeps around it and the core breathes; reduced motion stills both.
 */
export function AgentMark({ state = 'idle', size = 32 }: { state?: MarkState; size?: number }) {
  const tone = state === 'error' ? 'text-red-400' : 'text-brand-600'
  return (
    <span
      className="relative inline-flex shrink-0 items-center justify-center"
      style={{ width: size, height: size }}
      role="img"
      aria-label={state === 'working' ? 'Assistant is working' : 'Assistant'}
    >
      {state === 'working' && (
        <span
          aria-hidden
          className="absolute inset-0 animate-spin-slow rounded-full motion-reduce:animate-none"
          style={{
            background:
              'conic-gradient(from 0deg, transparent 0deg, var(--color-brand-600) 90deg, transparent 180deg, transparent 360deg)',
            mask: 'radial-gradient(farthest-side, transparent calc(100% - 2px), #000 calc(100% - 2px))',
            WebkitMask: 'radial-gradient(farthest-side, transparent calc(100% - 2px), #000 calc(100% - 2px))',
          }}
        />
      )}
      <span
        className={`absolute rounded-full bg-brand-100 shadow-[0_0_0_0.5px_rgba(69,194,184,0.25)] ${
          state === 'working' ? 'inset-[3px]' : 'inset-0'
        }`}
      />
      <svg
        viewBox="0 0 24 24"
        aria-hidden
        className={`relative ${tone} ${state === 'working' ? 'animate-breathe motion-reduce:animate-none' : ''}`}
        style={{ width: size * 0.56, height: size * 0.56 }}
        fill="none"
        stroke="currentColor"
        strokeWidth={1.75}
        strokeLinecap="round"
      >
        <ellipse cx="12" cy="12" rx="9.5" ry="4.2" transform="rotate(-28 12 12)" opacity="0.55" />
        <circle cx="12" cy="12" r="2.6" fill="currentColor" stroke="none" />
        <circle cx="19.6" cy="7.6" r="1.7" fill="currentColor" stroke="none" />
      </svg>
    </span>
  )
}

const PHASES: { name: StepName; label: string; working: string }[] = [
  { name: 'intent', label: 'Understand', working: 'Reading your question' },
  { name: 'retrieve_schema', label: 'Find tables', working: 'Finding the relevant tables' },
  { name: 'generate_sql', label: 'Write SQL', working: 'Writing SQL' },
  { name: 'validate_sql', label: 'Check', working: 'Checking the SQL is safe' },
  { name: 'execute', label: 'Run', working: 'Running the query' },
  { name: 'interpret', label: 'Summarize', working: 'Summarizing the results' },
]

/**
 * Live progress while the assistant answers: the current step as shimmering text, and one
 * segment per pipeline phase (done, in progress, or not reached yet). Built from the real
 * step stream, so a retry or a refusal shows up as it happens.
 */
export function AgentThinking({ steps }: { steps: Step[] }) {
  const current = [...steps].reverse().find((s) => s.status === 'running')
  const retries = steps.filter((s) => s.name === 'retry').length
  const latest = (name: StepName) => {
    for (let i = steps.length - 1; i >= 0; i--) if (steps[i].name === name) return steps[i]
    return undefined
  }
  const text = current?.name === 'retry' ? 'Fixing a rejected query' : (PHASES.find((p) => p.name === current?.name)?.working ?? 'Starting')

  return (
    <div className="flex flex-col gap-3 pt-1" aria-live="polite">
      <p
        className="w-fit animate-shimmer bg-[linear-gradient(90deg,#8e8e93_0%,#8e8e93_35%,#f5f5f7_50%,#8e8e93_65%,#8e8e93_100%)] bg-[length:200%_100%] bg-clip-text text-[17px] text-transparent motion-reduce:animate-none motion-reduce:bg-none motion-reduce:text-slate-500"
      >
        {text}…
      </p>
      <ol className="flex flex-wrap items-center gap-1.5" aria-label="Progress">
        {PHASES.map((p) => {
          const s = latest(p.name)
          const state = !s ? 'todo' : s.status === 'running' ? 'now' : s.status === 'error' ? 'error' : 'done'
          return (
            <li key={p.name} className="flex flex-col gap-1" title={p.label}>
              <span
                className={`block h-1 w-10 rounded-full transition-colors duration-300 ${
                  state === 'done'
                    ? 'bg-brand-600'
                    : state === 'now'
                      ? 'animate-pulse bg-brand-400 motion-reduce:animate-none'
                      : state === 'error'
                        ? 'bg-red-400'
                        : 'bg-slate-200'
                }`}
              />
              <span className={`text-[11px] ${state === 'todo' ? 'text-slate-400' : 'text-slate-600'}`}>
                <span className="sr-only">{state === 'done' ? 'Done: ' : state === 'now' ? 'In progress: ' : ''}</span>
                {p.label}
              </span>
            </li>
          )
        })}
      </ol>
      {retries > 0 && (
        <p className="text-xs text-amber-400">
          {retries === 1 ? 'The first query was rejected; ' : `${retries} queries were rejected; `}
          the assistant is correcting it.
        </p>
      )}
    </div>
  )
}
