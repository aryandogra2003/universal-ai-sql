import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { useChat, useDeleteChat, useRenameChat } from '../api/chats'
import { useConnections } from '../api/connections'
import { useAskStream, useSystemStatus } from '../api/query'
import type { Chat, Connection, QueryResult } from '../api/types'
import { AgentMark, AgentThinking } from '../components/Agent'
import { Icon } from '../components/icons'
import { Inspector, ReplyActions, type InspectTab, type ReplyEvidence } from '../components/Inspector'
import { SidebarToggle } from '../components/Layout'
import { AnswerBody } from '../components/ResultView'
import { useSidebar } from '../components/sidebarContext'
import { Button, EmptyState, IconButton, Notice } from '../components/ui'

const EXAMPLES = [
  'Top 5 customers by total spend',
  'Total sales per month',
  'Which genres have the most tracks?',
]

/**
 * A chat with one database: /ask?connection=..&chat=..
 * Each chat gets its own ChatView instance, so opening another chat (or "New chat") starts
 * from a clean slate instead of carrying the previous chat's in-flight state.
 */
export function Ask() {
  const [params] = useSearchParams()
  const location = useLocation()
  const chatId = params.get('chat')
  return <ChatView key={chatId ?? `new-${location.key}`} chatId={chatId} />
}

function ChatView({ chatId }: { chatId: string | null }) {
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const location = useLocation()
  const switchedFrom = (location.state as { switchedFrom?: string } | null)?.switchedFrom
  const connections = useConnections()
  const status = useSystemStatus()
  const stream = useAskStream()
  const chat = useChat(chatId)
  // "Ask again" from the query log links to /ask?connection=..&q=.. which prefills the box.
  const [question, setQuestion] = useState(params.get('q') ?? '')
  const [asked, setAsked] = useState('')
  const endRef = useRef<HTMLDivElement>(null)
  // Which reply's details are in the side panel. Kept while closing so it can slide out with content.
  const [inspect, setInspect] = useState<{ id: string; tab: InspectTab; open: boolean } | null>(null)
  const closeInspector = useCallback(() => setInspect((i) => (i ? { ...i, open: false } : i)), [])
  const openInspector = (id: string, tab: InspectTab) =>
    setInspect((i) => (i?.open && i.id === id && i.tab === tab ? { ...i, open: false } : { id, tab, open: true }))

  const synced = connections.data?.filter((c) => c.schema_synced_at) ?? []
  const connectionId = chat.data?.connection_id ?? params.get('connection') ?? synced[0]?.id ?? ''
  const connection = synced.find((c) => c.id === connectionId)

  const messages = chat.data?.messages ?? []
  const fresh = stream.result && !messages.some((m) => m.id === stream.result?.id) ? [stream.result] : []
  const turns: QueryResult[] = [...messages, ...fresh]
  const pending = stream.running || Boolean(stream.error)

  // The first answer of a new chat carries its id: put it in the URL so follow-ups continue it.
  useEffect(() => {
    const sid = stream.result?.session_id
    if (sid && !chatId) {
      const p = new URLSearchParams(params)
      p.set('chat', sid)
      p.delete('q')
      setParams(p, { replace: true })
    }
  }, [stream.result, chatId, params, setParams])

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [turns.length, pending])

  const submit = () => {
    const q = question.trim()
    if (!q || !connection || stream.running) return
    setAsked(q)
    setQuestion('')
    stream.ask(connection.id, q, chatId ?? stream.result?.session_id)
  }

  const chooseConnection = (id: string) => {
    if (id === connection?.id) return
    if (chatId || turns.length > 0 || pending) {
      // A chat's SQL is written for one schema, so a different database means a new chat.
      // The current one stays in the sidebar.
      navigate(`/ask?connection=${id}`, { state: { switchedFrom: connection?.name } })
    } else {
      const p = new URLSearchParams(params)
      p.set('connection', id)
      setParams(p, { replace: true })
    }
  }

  if (connections.data && synced.length === 0) {
    return (
      <Frame chat={null} connection={undefined} synced={[]} onConnection={() => {}}>
        <div className="mx-auto max-w-xl px-5 py-24">
          <EmptyState title="Connect a database to start">
            <Link to="/connections" className="font-medium text-brand-700 hover:underline">
              Add a connection and sync its schema
            </Link>
            . The Chinook sample music store is one click away.
          </EmptyState>
        </div>
      </Frame>
    )
  }

  const empty = turns.length === 0 && !pending && !(chatId && chat.isPending)

  // The in-flight reply is "pending"; once it finishes, the same panel shows its result.
  const evidenceFor = (id: string): { question: string; evidence: ReplyEvidence } | null => {
    if (id === 'pending') {
      if (pending) return { question: asked, evidence: { steps: stream.steps, sql: stream.sql } }
      const r = stream.result
      return r ? { question: r.question, evidence: { steps: r.steps, sql: r.sql, result: r } } : null
    }
    const t = turns.find((x) => x.id === id)
    return t ? { question: t.question, evidence: { steps: t.steps, sql: t.sql, result: t } } : null
  }
  const inspected = inspect ? evidenceFor(inspect.id) : null
  const activeTab = (id: string) => (inspect?.open && inspect.id === id ? inspect.tab : null)

  return (
    <Frame
      chat={chat.data ?? null}
      connection={connection}
      synced={synced}
      onConnection={chooseConnection}
      aside={
        <Inspector
          open={Boolean(inspect?.open && inspected)}
          tab={inspect?.tab ?? 'safety'}
          onTab={(tab) => setInspect((i) => (i ? { ...i, tab } : i))}
          onClose={closeInspector}
          question={inspected?.question ?? ''}
          evidence={inspected?.evidence ?? null}
        />
      }
    >
      <div className="mx-auto flex w-full max-w-[72rem] flex-1 flex-col px-5 md:px-8">
        {status.data && !status.data.llm_configured && (
          <div className="pt-4">
            <Notice tone="error">
              No language model is configured on the server. Set GROQ_API_KEY or OPENROUTER_API_KEY, or run Ollama.
            </Notice>
          </div>
        )}
        {chat.error && (
          <div className="pt-4">
            <Notice tone="error">{chat.error.message}</Notice>
          </div>
        )}

        {empty ? (
          <div className="mx-auto flex w-full max-w-[52rem] flex-1 flex-col justify-center pt-16 pb-8">
            {switchedFrom && (
              <p className="mb-6 w-fit rounded-full bg-fill px-3.5 py-1.5 text-sm text-slate-600">
                New chat for {connection?.name}. Your {switchedFrom} chat is in the sidebar.
              </p>
            )}
            <AgentMark size={44} />
            <h1 className="mt-6 text-[2.25rem] leading-[1.1] font-semibold tracking-[-0.025em] text-ink">
              What would you like to know?
            </h1>
            <p className="mt-3 text-[17px] leading-relaxed text-slate-600">
              Ask about {connection?.name ?? 'your data'} in plain English. Follow-ups keep the context.
            </p>
            <ul className="mt-8 flex flex-wrap gap-2">
              {EXAMPLES.map((ex) => (
                <li key={ex}>
                  <button
                    type="button"
                    onClick={() => setQuestion(ex)}
                    className="rounded-full bg-fill px-4 py-2 text-sm text-ink transition-[background-color,transform] duration-150 hover:bg-slate-200 active:scale-[0.97]"
                  >
                    {ex}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <div className="flex flex-1 flex-col gap-14 pt-8 pb-10">
            {chatId && chat.isPending && <p className="text-slate-500">Loading the conversation…</p>}

            {turns.map((t) => (
              <Turn key={t.id} question={t.question} resolved={t.resolved_question} agent={t.status === 'error' ? 'error' : 'idle'}>
                <AnswerBody result={t} />
                <ReplyActions
                  evidence={{ steps: t.steps, sql: t.sql, result: t }}
                  activeTab={activeTab(t.id)}
                  onOpen={(tab) => openInspector(t.id, tab)}
                />
              </Turn>
            ))}

            {pending && (
              <Turn question={asked} agent={stream.error ? 'error' : 'working'}>
                {stream.error ? (
                  <Notice tone="error">{stream.error}</Notice>
                ) : (
                  <>
                    <AgentThinking steps={stream.steps} />
                    <ReplyActions
                      evidence={{ steps: stream.steps, sql: stream.sql }}
                      activeTab={activeTab('pending')}
                      onOpen={(tab) => openInspector('pending', tab)}
                    />
                  </>
                )}
              </Turn>
            )}
          </div>
        )}

        <Composer
          value={question}
          onChange={setQuestion}
          onSubmit={submit}
          running={stream.running}
          followUp={turns.length > 0}
          disabled={!connection}
        />
        {/* Below the composer, so scrolling here shows the whole last answer. */}
        <div ref={endRef} />
      </div>
    </Frame>
  )
}

/** Full-height column: translucent top bar, scrolling thread, floating composer. */
type FrameProps = {
  chat: Chat | null
  connection: Connection | undefined
  synced: Connection[]
  onConnection: (id: string) => void
}

function Frame({ children, aside, ...bar }: FrameProps & { children: React.ReactNode; aside?: React.ReactNode }) {
  return (
    <div className="flex min-h-full">
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar {...bar} />
        {children}
      </div>
      {aside}
    </div>
  )
}

function TopBar({ chat, connection, synced, onConnection }: FrameProps) {
  const { open } = useSidebar()
  const navigate = useNavigate()
  const rename = useRenameChat()
  const del = useDeleteChat()
  const [editing, setEditing] = useState(false)
  const [title, setTitle] = useState('')
  const [confirming, setConfirming] = useState(false)

  return (
    <header className="material sticky top-0 z-20 bg-canvas/80 backdrop-blur-xl backdrop-saturate-150">
      <div className="flex h-14 items-center gap-2 px-3">
        {!open && <SidebarToggle />}
        <div className="min-w-0 flex-1 px-1">
          {chat && editing ? (
            <form
              className="flex items-center gap-2"
              onSubmit={(e) => {
                e.preventDefault()
                if (title.trim()) rename.mutate({ id: chat.id, title: title.trim() }, { onSuccess: () => setEditing(false) })
              }}
            >
              <input
                autoFocus
                aria-label="Chat name"
                value={title}
                maxLength={200}
                onChange={(e) => setTitle(e.target.value)}
                onKeyDown={(e) => e.key === 'Escape' && setEditing(false)}
                className="min-w-0 flex-1 rounded-lg bg-fill px-2.5 py-1 text-[15px] font-semibold outline-none focus:shadow-[0_0_0_2px_var(--color-brand-500)]"
              />
              <Button type="submit" variant="primary" disabled={rename.isPending}>
                Save
              </Button>
              <Button variant="ghost" onClick={() => setEditing(false)}>
                Cancel
              </Button>
            </form>
          ) : (
            <div className="flex min-w-0 items-baseline gap-2">
              <h1 className="truncate text-[15px] font-semibold tracking-[-0.01em]">{chat?.title ?? 'New chat'}</h1>
              {connection && <DatabaseSwitcher synced={synced} value={connection.id} onChange={onConnection} />}
            </div>
          )}
        </div>

        {chat && !editing && (
          <div className="flex items-center gap-1">
            {confirming ? (
              <>
                <span className="hidden text-sm text-slate-600 sm:inline">Delete this chat?</span>
                <Button
                  variant="danger"
                  disabled={del.isPending}
                  onClick={() => del.mutate(chat.id, { onSuccess: () => navigate('/ask', { replace: true }) })}
                >
                  Delete
                </Button>
                <Button variant="ghost" onClick={() => setConfirming(false)}>
                  Cancel
                </Button>
              </>
            ) : (
              <>
                <IconButton
                  label="Rename chat"
                  onClick={() => {
                    setTitle(chat.title)
                    setEditing(true)
                  }}
                >
                  <Icon name="pencil" />
                </IconButton>
                <IconButton label="Delete chat" onClick={() => setConfirming(true)}>
                  <Icon name="trash" />
                </IconButton>
              </>
            )}
          </div>
        )}
      </div>
      {/* A soft edge where content scrolls under the bar, instead of a hard rule. */}
      <div aria-hidden className="pointer-events-none absolute inset-x-0 top-full h-4 bg-gradient-to-b from-canvas/80 to-transparent" />
      {(rename.error || del.error) && (
        <div className="px-4 pb-2">
          <Notice tone="error">{(rename.error ?? del.error)?.message}</Notice>
        </div>
      )}
    </header>
  )
}

function Turn({
  question,
  resolved,
  agent,
  children,
}: {
  question: string
  resolved?: string | null
  agent: 'idle' | 'working' | 'error'
  children: React.ReactNode
}) {
  return (
    <article className="flex flex-col gap-6">
      <div className="flex flex-col items-end gap-1.5">
        <p className="max-w-[min(42rem,85%)] rounded-[1.25rem] bg-fill px-4 py-2.5 text-[15px] leading-relaxed whitespace-pre-wrap text-ink">
          {question}
        </p>
        {resolved && <p className="max-w-[min(42rem,85%)] text-right text-xs text-slate-500">Answered as “{resolved}”</p>}
      </div>
      {/* The reply hangs from the assistant's mark, so its content lines up in one column. */}
      <div className="grid grid-cols-[2rem_minmax(0,1fr)] gap-x-4">
        <div className="pt-0.5">
          <AgentMark state={agent} />
        </div>
        <div className="flex min-w-0 flex-col gap-6">{children}</div>
      </div>
    </article>
  )
}

/** The chat's database, as a pill. Picking another one starts a new chat (see chooseConnection). */
function DatabaseSwitcher({
  synced,
  value,
  onChange,
}: {
  synced: Connection[]
  value: string
  onChange: (id: string) => void
}) {
  const navigate = useNavigate()
  return (
    <label className="relative flex shrink-0 items-center gap-1.5 rounded-full bg-fill py-1 pr-2 pl-2.5 text-[13px] text-slate-700 transition-colors hover:bg-slate-200">
      <Icon name="database" className="h-3.5 w-3.5 text-brand-600" />
      <span className="sr-only">Database (changing it starts a new chat)</span>
      <select
        value={value}
        onChange={(e) => (e.target.value === '__manage' ? navigate('/connections') : onChange(e.target.value))}
        title="Switch database (starts a new chat)"
        className="max-w-[14rem] cursor-pointer appearance-none truncate bg-transparent pr-4 font-medium text-ink outline-none"
      >
        {synced.map((c) => (
          <option key={c.id} value={c.id}>
            {c.name}
          </option>
        ))}
        <option value="__manage">Manage connections…</option>
      </select>
      <Icon name="chevron" className="pointer-events-none absolute right-2 h-3 w-3 rotate-90 text-slate-500" />
    </label>
  )
}

function Composer({
  value,
  onChange,
  onSubmit,
  running,
  followUp,
  disabled,
}: {
  value: string
  onChange: (v: string) => void
  onSubmit: () => void
  running: boolean
  followUp: boolean
  disabled: boolean
}) {
  const ref = useRef<HTMLTextAreaElement>(null)
  // Grow with the text, up to about eight lines.
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 208)}px`
  }, [value])

  const canSend = Boolean(value.trim()) && !running && !disabled
  const send = (
    <button
      type="submit"
      disabled={!canSend}
      aria-label={running ? 'Answering' : 'Ask'}
      title={running ? 'Answering' : 'Ask (Enter)'}
      className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand-600 text-on-brand transition-[background-color,transform] duration-150 hover:bg-brand-700 active:scale-[0.92] disabled:bg-slate-300"
    >
      {running ? (
        <span className="block h-3.5 w-3.5 animate-spin rounded-full border-2 border-white/40 border-t-white motion-reduce:animate-none" />
      ) : (
        <Icon name="arrowUp" className="h-[18px] w-[18px]" />
      )}
    </button>
  )
  return (
    <div className="sticky bottom-0 z-10 mx-auto w-full max-w-[52rem] pt-2 pb-5 shadow-[0_2rem_0_var(--color-canvas)]">
      <div aria-hidden className="pointer-events-none absolute inset-x-0 -top-6 h-8 bg-gradient-to-t from-canvas to-transparent" />
      <form
        className="material relative rounded-[1.5rem] bg-canvas/85 p-2 shadow-[0_0_0_0.5px_rgba(255,255,255,0.1),0_10px_40px_rgba(0,0,0,0.45)] backdrop-blur-xl transition-shadow duration-200 focus-within:shadow-[0_0_0_1px_var(--color-brand-400),0_10px_40px_rgba(0,0,0,0.45)]"
        onSubmit={(e) => {
          e.preventDefault()
          onSubmit()
        }}
      >
        <div className="flex items-end gap-2">
          <textarea
            ref={ref}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault()
                onSubmit()
              }
            }}
            rows={1}
            maxLength={2000}
            placeholder={followUp ? 'Ask a follow-up' : 'Ask anything about your data'}
            aria-label="Your question"
            className="block min-w-0 flex-1 resize-none bg-transparent px-3 py-1 text-[16px] leading-6 outline-none placeholder:text-slate-400 focus-visible:outline-none"
          />
          {send}
        </div>
      </form>
    </div>
  )
}
