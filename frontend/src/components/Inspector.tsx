import { useEffect, useRef } from 'react'
import type { QueryResult, Step } from '../api/types'
import { useMediaQuery } from '../lib/useMediaQuery'
import { Icon, type IconName } from './icons'
import { SqlBlock } from './ResultView'
import { SafetyChecksList } from './SafetyChecks'
import { summarizeSafety, useSafetyReport } from './safetyReport'
import { StepTimeline } from './StepTimeline'
import { IconButton } from './ui'

export type InspectTab = 'safety' | 'sql' | 'steps'

/** What one reply is made of: enough to fill the inspector, live or finished. */
export type ReplyEvidence = { steps: Step[]; sql: string | null; result?: QueryResult }

/**
 * A quiet row under a reply: how the answer was produced, one tap from the details.
 * The row itself already tells you the outcome (checks passed or blocked, run time).
 */
export function ReplyActions({
  evidence,
  activeTab,
  onOpen,
}: {
  evidence: ReplyEvidence
  activeTab: InspectTab | null
  onOpen: (tab: InspectTab) => void
}) {
  const report = useSafetyReport(evidence.steps, evidence.result)
  const safety = summarizeSafety(report)
  const r = evidence.result
  const live = r === undefined
  const secs = r ? `${(r.usage.latency_ms / 1000).toFixed(1)} s` : `${evidence.steps.length} steps`

  return (
    <div className="-ml-2 flex flex-wrap items-center gap-1" role="group" aria-label="How this answer was produced">
      <Action
        icon="shield"
        active={activeTab === 'safety'}
        onClick={() => onOpen('safety')}
        tone={safety.tone === 'fail' ? 'fail' : safety.tone === 'pass' && !live ? 'pass' : 'neutral'}
      >
        {report.kind === 'none' ? 'Nothing ran' : safety.tone === 'pass' ? 'Safety checks passed' : safety.text}
      </Action>
      {evidence.sql && (
        <Action icon="code" active={activeTab === 'sql'} onClick={() => onOpen('sql')}>
          SQL
        </Action>
      )}
      {evidence.steps.length > 0 && (
        <Action icon="pulse" active={activeTab === 'steps'} onClick={() => onOpen('steps')}>
          {secs}
        </Action>
      )}
    </div>
  )
}

function Action({
  icon,
  active,
  onClick,
  tone = 'neutral',
  children,
}: {
  icon: IconName
  active: boolean
  onClick: () => void
  tone?: 'neutral' | 'pass' | 'fail'
  children: React.ReactNode
}) {
  const color = tone === 'fail' ? 'text-red-400' : tone === 'pass' ? 'text-emerald-400' : 'text-slate-500'
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[13px] transition-[background-color,color,transform] duration-150 active:scale-[0.96] ${
        active ? 'bg-white/[0.1] text-ink' : 'text-slate-500 hover:bg-white/[0.06] hover:text-slate-700'
      }`}
    >
      <Icon name={icon} className={`h-3.5 w-3.5 ${active ? 'text-ink' : color}`} />
      {children}
    </button>
  )
}

const TABS: { id: InspectTab; label: string }[] = [
  { id: 'safety', label: 'Safety' },
  { id: 'sql', label: 'SQL' },
  { id: 'steps', label: 'Steps' },
]

/**
 * Details for one reply, beside the conversation. On wide screens it is a column that
 * pushes the thread aside (nothing is covered); narrower, it slides over from the right.
 * It enters and leaves along the same edge, and Escape closes it.
 */
export function Inspector({
  open,
  tab,
  onTab,
  onClose,
  question,
  evidence,
}: {
  open: boolean
  tab: InspectTab
  onTab: (t: InspectTab) => void
  onClose: () => void
  question: string
  evidence: ReplyEvidence | null
}) {
  const wide = useMediaQuery('(min-width: 1280px)')
  const panelRef = useRef<HTMLElement>(null)

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    if (!wide) panelRef.current?.focus() // overlay: move focus into it
    return () => window.removeEventListener('keydown', onKey)
  }, [open, wide, onClose])

  const panel = (
    <aside
      ref={panelRef}
      tabIndex={-1}
      aria-label="Answer details"
      className="flex h-full w-[26rem] max-w-[100vw] flex-col bg-paper outline-none"
    >
      <div className="flex items-start gap-2 px-5 pt-4 pb-3">
        <div className="min-w-0 flex-1">
          <h2 className="text-[15px] font-semibold">Answer details</h2>
          <p className="mt-0.5 line-clamp-2 text-[13px] text-slate-500">{question}</p>
        </div>
        <IconButton label="Close details" onClick={onClose}>
          <Icon name="cross" />
        </IconButton>
      </div>

      {/* Segmented control */}
      <div role="tablist" aria-label="Details" className="mx-5 grid grid-cols-3 rounded-lg bg-fill p-0.5">
        {TABS.map((t) => {
          const disabled = t.id === 'sql' && !evidence?.sql
          return (
            <button
              key={t.id}
              role="tab"
              aria-selected={tab === t.id}
              disabled={disabled}
              onClick={() => onTab(t.id)}
              className={`rounded-md py-1 text-[13px] font-medium transition-[background-color,color] duration-200 disabled:opacity-35 ${
                tab === t.id ? 'bg-slate-300 text-ink shadow-[0_1px_2px_rgba(0,0,0,0.4)]' : 'text-slate-600 hover:text-ink'
              }`}
            >
              {t.label}
            </button>
          )
        })}
      </div>

      <div role="tabpanel" className="min-h-0 flex-1 overflow-y-auto px-5 pt-5 pb-8">
        {evidence && <TabBody tab={tab} evidence={evidence} />}
      </div>
    </aside>
  )

  if (wide) {
    return (
      <div
        className={`sticky top-0 h-dvh shrink-0 self-start overflow-hidden border-l border-white/[0.06] transition-[width] duration-300 ease-fluid ${
          open ? 'w-[26rem]' : 'w-0 border-l-0'
        }`}
        inert={!open}
      >
        {panel}
      </div>
    )
  }
  return (
    <>
      <div
        aria-hidden
        onClick={onClose}
        className={`fixed inset-0 z-40 bg-black/50 transition-opacity duration-300 ${open ? 'opacity-100' : 'pointer-events-none opacity-0'}`}
      />
      <div
        className={`fixed inset-y-0 right-0 z-50 shadow-2xl transition-transform duration-300 ease-fluid ${
          open ? 'translate-x-0' : 'translate-x-full shadow-none'
        }`}
        inert={!open}
      >
        {panel}
      </div>
    </>
  )
}

function TabBody({ tab, evidence }: { tab: InspectTab; evidence: ReplyEvidence }) {
  const report = useSafetyReport(evidence.steps, evidence.result)
  const r = evidence.result
  if (tab === 'sql') {
    return evidence.sql ? (
      <SqlBlock sql={evidence.sql} live={r === undefined} />
    ) : (
      <p className="text-sm text-slate-500">No SQL was written for this question.</p>
    )
  }
  if (tab === 'steps') {
    return (
      <>
        {r && (
          <dl className="mb-5 grid grid-cols-3 gap-2 text-center">
            <Stat label="Time" value={`${(r.usage.latency_ms / 1000).toFixed(1)} s`} />
            <Stat label="Tokens in" value={r.usage.prompt_tokens.toLocaleString()} />
            <Stat label="Tokens out" value={r.usage.completion_tokens.toLocaleString()} />
          </dl>
        )}
        <StepTimeline steps={evidence.steps} />
      </>
    )
  }
  return <SafetyChecksList report={report} />
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl bg-fill px-2 py-2.5">
      <dt className="text-[11px] text-slate-500">{label}</dt>
      <dd className="mt-0.5 text-[15px] font-semibold tabular-nums">{value}</dd>
    </div>
  )
}
