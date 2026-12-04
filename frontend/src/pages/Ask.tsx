import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useConnections } from '../api/connections'
import { useAskStream, useSystemStatus } from '../api/query'
import { ResultView, SqlBlock } from '../components/ResultView'
import { StepTimeline } from '../components/StepTimeline'
import { Button, EmptyState, Notice, PageHeader } from '../components/ui'

const EXAMPLES = [
  'How many rows does each table have?',
  'What are the top 5 customers by total spend?',
  'Show total sales per month',
]

export function Ask() {
  const [params, setParams] = useSearchParams()
  const connections = useConnections()
  const status = useSystemStatus()
  const stream = useAskStream()
  // "Ask again" from History links to /ask?connection=..&q=.. which prefills the box.
  const [question, setQuestion] = useState(params.get('q') ?? '')

  const synced = connections.data?.filter((c) => c.schema_synced_at) ?? []
  const connectionId = params.get('connection') ?? synced[0]?.id ?? ''
  const connection = synced.find((c) => c.id === connectionId)

  const submit = () => {
    const q = question.trim()
    if (!q || !connection || stream.running) return
    stream.ask(connection.id, q)
  }

  if (connections.data && synced.length === 0) {
    return (
      <div className="max-w-3xl">
        <PageHeader title="Ask your database" />
        <EmptyState title="No synced connections yet">
          <Link to="/connections" className="font-medium text-blue-800 hover:underline">
            Add a connection and sync its schema
          </Link>{' '}
          to start asking questions.
        </EmptyState>
      </div>
    )
  }

  return (
    <div className="max-w-5xl">
      <PageHeader title="Ask your database" subtitle="Questions in plain English, answered with read-only SQL." />

      {status.data && !status.data.llm_configured && (
        <div className="mb-4">
          <Notice tone="error">
            No language model is configured on the server. Set GROQ_API_KEY or OPENROUTER_API_KEY, or run Ollama.
          </Notice>
        </div>
      )}

      <form
        className="rounded-xl border border-slate-200 bg-white p-4"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
          <label htmlFor="conn" className="text-slate-500">
            Database
          </label>
          <select
            id="conn"
            value={connection?.id ?? ''}
            onChange={(e) => {
              const p = new URLSearchParams(params)
              p.set('connection', e.target.value)
              setParams(p, { replace: true })
              stream.reset()
            }}
            className="rounded-md border border-slate-300 bg-white px-2 py-1"
          >
            {synced.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </div>
        <textarea
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              submit()
            }
          }}
          rows={2}
          maxLength={2000}
          placeholder="e.g. Which 5 artists have the most albums?"
          aria-label="Your question"
          className="block w-full resize-y rounded-md border border-slate-300 px-3 py-2 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-100"
        />
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-2">
            {!question &&
              EXAMPLES.map((ex) => (
                <button
                  key={ex}
                  type="button"
                  onClick={() => setQuestion(ex)}
                  className="rounded-full border border-slate-200 px-3 py-1 text-xs text-slate-600 hover:bg-slate-50"
                >
                  {ex}
                </button>
              ))}
          </div>
          <Button variant="primary" type="submit" disabled={!question.trim() || !connection || stream.running}>
            {stream.running ? 'Answering…' : 'Ask'}
          </Button>
        </div>
      </form>

      <div className="mt-6">
        {stream.error && <Notice tone="error">{stream.error}</Notice>}

        {stream.running && (
          <div className="grid gap-4 md:grid-cols-[18rem_1fr]">
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <StepTimeline steps={stream.steps} />
            </div>
            {stream.sql && <SqlBlock sql={stream.sql} />}
          </div>
        )}

        {stream.result && <ResultView result={stream.result} />}
      </div>
    </div>
  )
}
