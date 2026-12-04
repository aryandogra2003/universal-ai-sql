import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  useConnections,
  useCreateConnection,
  useDeleteConnection,
  useSyncSchema,
  useTestConnection,
} from '../api/connections'
import { useSystemStatus } from '../api/query'
import type { Connection, ConnectionCreate, Dialect, SslMode } from '../api/types'
import { Button, EmptyState, Notice, PageHeader } from '../components/ui'
import { hostedProvider, parsePostgresUrl } from '../lib/connectionUrl'
import { formatDateTime } from '../lib/format'
import { useWorkspace } from '../workspace/WorkspaceContext'

export function Connections() {
  const { can } = useWorkspace()
  const connections = useConnections()
  const [adding, setAdding] = useState(false)

  return (
    <div className="max-w-4xl">
      <PageHeader
        title="Connections"
        subtitle="Databases this workspace can ask questions about."
        actions={
          can('analyst') &&
          !adding && (
            <Button variant="primary" onClick={() => setAdding(true)}>
              + Add connection
            </Button>
          )
        }
      />

      {adding && <ConnectionForm onDone={() => setAdding(false)} />}

      {connections.isPending && <div className="text-sm text-slate-500">Loading…</div>}
      {connections.error && <Notice tone="error">{connections.error.message}</Notice>}
      {connections.data?.length === 0 && !adding && (
        <EmptyState title="No connections yet">
          {can('analyst')
            ? 'Add a database to start exploring its schema and asking questions.'
            : 'Ask an analyst or admin in this workspace to add one.'}
        </EmptyState>
      )}
      <ul className="flex flex-col gap-3">
        {connections.data?.map((c) => <ConnectionRow key={c.id} connection={c} />)}
      </ul>
    </div>
  )
}

function ConnectionRow({ connection: c }: { connection: Connection }) {
  const { can } = useWorkspace()
  const sync = useSyncSchema()
  const del = useDeleteConnection()
  const [confirming, setConfirming] = useState(false)

  return (
    <li className="rounded-2xl bg-paper shadow-[0_0_0_0.5px_rgba(255,255,255,0.08)] p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="font-medium">{c.name}</span>
            <span className="rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-600">{c.dialect}</span>
          </div>
          <div className="mt-1 truncate font-mono text-xs text-slate-500">
            {c.dialect === 'sqlite' ? c.database : `${c.username}@${c.host}:${c.port}/${c.database}`}
          </div>
          {c.ssl_mode && (
            <div className="mt-1 text-xs text-slate-500">
              {SSL_MODES.find((m) => m.value === c.ssl_mode)?.short ?? c.ssl_mode}
            </div>
          )}
          <div className="mt-1 text-xs text-slate-500">
            {c.schema_synced_at ? `Schema synced ${formatDateTime(c.schema_synced_at)}` : 'Schema never synced'}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {c.schema_synced_at && (
            <Link to={`/schema?connection=${c.id}`} className="text-sm font-medium text-brand-800 hover:underline">
              Browse schema
            </Link>
          )}
          {can('analyst') && (
            <Button onClick={() => sync.mutate(c.id)} disabled={sync.isPending}>
              {sync.isPending ? 'Syncing…' : 'Sync schema'}
            </Button>
          )}
          {can('admin') &&
            (confirming ? (
              <>
                <Button variant="danger" disabled={del.isPending} onClick={() => del.mutate(c.id)}>
                  {del.isPending ? 'Deleting…' : 'Confirm delete'}
                </Button>
                <Button variant="ghost" onClick={() => setConfirming(false)}>
                  Cancel
                </Button>
              </>
            ) : (
              <Button variant="ghost" onClick={() => setConfirming(true)}>
                Delete
              </Button>
            ))}
        </div>
      </div>
      {sync.data && (
        <div className="mt-3">
          <Notice tone="success">
            Synced {sync.data.tables} tables, {sync.data.columns} columns, {sync.data.relations} relations
            {sync.data.changed ? '.' : ' (no changes since last sync).'}
          </Notice>
        </div>
      )}
      {(sync.error || del.error) && (
        <div className="mt-3">
          <Notice tone="error">{(sync.error ?? del.error)?.message}</Notice>
        </div>
      )}
    </li>
  )
}

const DIALECTS: { value: Dialect; label: string; defaultPort: number }[] = [
  { value: 'postgres', label: 'PostgreSQL', defaultPort: 5432 },
  { value: 'mysql', label: 'MySQL / MariaDB', defaultPort: 3306 },
  { value: 'sqlite', label: 'SQLite (file on the server)', defaultPort: 0 },
]

const SSL_MODES: { value: SslMode; label: string; short: string }[] = [
  { value: 'prefer', label: 'Encrypt if the server supports it', short: 'SSL when available' },
  { value: 'require', label: 'Always encrypt', short: 'SSL required' },
  { value: 'verify-full', label: 'Always encrypt and verify the certificate', short: 'SSL, certificate verified' },
  { value: 'disable', label: 'Never encrypt', short: 'No SSL' },
]

const EMPTY: ConnectionCreate = {
  name: '',
  dialect: 'postgres',
  host: '',
  port: 5432,
  database: '',
  username: '',
  password: '',
  ssl_mode: 'prefer',
}

// Local docker compose sample database (only offered in development builds).
const CHINOOK_SAMPLE: ConnectionCreate = {
  name: 'Chinook (sample)',
  dialect: 'postgres',
  host: 'localhost',
  port: 5433,
  database: 'chinook',
  username: 'chinook',
  password: 'chinook',
  ssl_mode: 'disable',
}

function ConnectionForm({ onDone }: { onDone: () => void }) {
  const [form, setForm] = useState<ConnectionCreate>(EMPTY)
  const status = useSystemStatus()
  const available = new Set(status.data?.dialects ?? ['postgres'])
  const isFile = form.dialect === 'sqlite'
  const isPostgres = form.dialect === 'postgres'
  const provider = isPostgres ? hostedProvider(form.host) : null
  const [urlText, setUrlText] = useState('')
  const [urlNote, setUrlNote] = useState<{ tone: 'success' | 'error'; text: string } | null>(null)
  const test = useTestConnection()
  const create = useCreateConnection()
  const sync = useSyncSchema()

  const set = <K extends keyof ConnectionCreate>(key: K, value: ConnectionCreate[K]) => {
    setForm((f) => ({ ...f, [key]: value }))
    test.reset() // a test result only applies to the details it was run with
  }

  const setHost = (host: string) => {
    // Hosted providers refuse unencrypted connections, so don't leave a weaker mode selected.
    const upgrade = hostedProvider(host) && (form.ssl_mode === 'prefer' || form.ssl_mode === 'disable')
    setForm((f) => ({ ...f, host, ...(upgrade ? { ssl_mode: 'require' as const } : {}) }))
    test.reset()
  }

  const fillFromUrl = (raw: string) => {
    setUrlText(raw)
    if (!raw.trim()) return setUrlNote(null)
    const parsed = parsePostgresUrl(raw)
    if (!parsed.ok) return setUrlNote({ tone: 'error', text: parsed.error })
    setForm((f) => ({ ...f, ...parsed.fields, name: f.name || parsed.provider || parsed.fields.host || '' }))
    test.reset()
    setUrlText('') // don't keep a copy of the password around in a second field
    const source = parsed.provider ? `the ${parsed.provider} connection string` : 'the connection string'
    setUrlNote({
      tone: 'success',
      text: parsed.fields.password
        ? `Filled in from ${source}.`
        : `Filled in from ${source}. Enter the password, it wasn't in the string.`,
    })
  }

  const save = () =>
    create.mutate(form, {
      onSuccess: (conn) => {
        // Discover the schema right away. The row updates when it finishes; if it fails,
        // "Sync schema" on the row retries and shows the error.
        sync.mutate(conn.id)
        onDone()
      },
    })

  return (
    <form
      className="mb-6 rounded-2xl bg-paper shadow-[0_0_0_0.5px_rgba(255,255,255,0.08)] p-5"
      onSubmit={(e) => {
        e.preventDefault()
        save()
      }}
    >
      <div className="mb-4 flex items-center justify-between">
        <h2 className="font-semibold">New connection</h2>
        {import.meta.env.DEV && (
          <Button
            variant="ghost"
            onClick={() => {
              setForm(CHINOOK_SAMPLE)
              test.reset()
            }}
          >
            Use Chinook sample
          </Button>
        )}
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-6">
        <TextField className="sm:col-span-3" label="Name" value={form.name} onChange={(v) => set('name', v)} />
        <label className="block text-sm sm:col-span-3">
          <span className="font-medium text-slate-700">Database type</span>
          <select
            value={form.dialect}
            onChange={(e) => {
              const dialect = e.target.value as Dialect
              const port = DIALECTS.find((d) => d.value === dialect)?.defaultPort ?? 0
              setForm((f) => ({ ...f, dialect, port }))
              test.reset()
            }}
            className="mt-1 block w-full rounded-lg border border-slate-200 bg-canvas px-3 py-2"
          >
            {DIALECTS.map((d) => (
              <option key={d.value} value={d.value} disabled={!available.has(d.value)}>
                {d.label}
                {available.has(d.value) ? '' : ' (not enabled on this server)'}
              </option>
            ))}
          </select>
        </label>
        {isFile ? (
          <TextField
            className="sm:col-span-6"
            label="Database file"
            value={form.database}
            onChange={(v) => set('database', v)}
            hint="Path relative to the server's SQLite directory, e.g. sales.db"
          />
        ) : (
          <>
            {isPostgres && (
              <div className="sm:col-span-6">
                <TextField
                  label="Connection string (optional)"
                  value={urlText}
                  onChange={fillFromUrl}
                  required={false}
                  autoComplete="off"
                  placeholder="postgresql://user:password@host:5432/database?sslmode=require"
                  hint="Paste the URI from Supabase or Neon to fill in the fields below."
                />
                {urlNote && (
                  <div className="mt-2">
                    <Notice tone={urlNote.tone}>{urlNote.text}</Notice>
                  </div>
                )}
              </div>
            )}
            <TextField className="sm:col-span-4" label="Host" value={form.host} onChange={setHost} />
            <TextField
              className="sm:col-span-2"
              label="Port"
              type="number"
              value={String(form.port)}
              onChange={(v) => set('port', Number(v))}
            />
            <TextField
              className="sm:col-span-2"
              label="Database"
              value={form.database}
              onChange={(v) => set('database', v)}
            />
            <TextField
              className="sm:col-span-2"
              label="Username"
              value={form.username}
              onChange={(v) => set('username', v)}
              autoComplete="off"
            />
            <TextField
              className="sm:col-span-2"
              label="Password"
              type="password"
              value={form.password}
              onChange={(v) => set('password', v)}
              autoComplete="new-password"
              required={false}
            />
            {isPostgres && (
              <label className="block text-sm sm:col-span-6">
                <span className="font-medium text-slate-700">Encryption (SSL)</span>
                <select
                  value={form.ssl_mode ?? 'prefer'}
                  onChange={(e) => set('ssl_mode', e.target.value as SslMode)}
                  className="mt-1 block w-full rounded-lg border border-slate-200 bg-canvas px-3 py-2"
                >
                  {SSL_MODES.map((m) => (
                    <option key={m.value} value={m.value}>
                      {m.label}
                    </option>
                  ))}
                </select>
                {provider === 'Supabase' && (
                  <span className="mt-1 block text-xs text-slate-500">
                    Supabase: use the Session pooler details from Connect in the dashboard. The direct
                    db.*.supabase.co host only works over IPv6. Supabase's certificate isn't signed by a public
                    authority, so use "Always encrypt".
                  </span>
                )}
                {provider === 'Neon' && (
                  <span className="mt-1 block text-xs text-slate-500">
                    Neon: "Always encrypt and verify the certificate" works, and pooled (-pooler) hosts are
                    supported. A suspended database can take a few seconds to wake on the first test.
                  </span>
                )}
              </label>
            )}
          </>
        )}
      </div>

      {!isFile && (
        <p className="mt-3 text-xs text-slate-500">
          The password is stored encrypted and is never shown again. Use a read-only database user.
        </p>
      )}

      <div className="mt-4 flex flex-col gap-2">
        {test.data && (
          <Notice tone={test.data.ok ? 'success' : 'error'}>
            {test.data.message}
            {test.data.ok && ` in ${Math.round(test.data.latency_ms)} ms`}
          </Notice>
        )}
        {(test.error || create.error) && <Notice tone="error">{(test.error ?? create.error)?.message}</Notice>}
      </div>

      <div className="mt-4 flex gap-2">
        <Button variant="primary" type="submit" disabled={create.isPending}>
          {create.isPending ? 'Saving…' : 'Save connection'}
        </Button>
        <Button onClick={() => test.mutate(form)} disabled={test.isPending}>
          {test.isPending ? 'Testing…' : 'Test connection'}
        </Button>
        <Button variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  )
}

function TextField({
  label,
  value,
  onChange,
  type = 'text',
  className = '',
  autoComplete,
  required = true,
  hint,
  placeholder,
}: {
  label: string
  value: string
  onChange: (v: string) => void
  type?: string
  className?: string
  autoComplete?: string
  required?: boolean
  hint?: string
  placeholder?: string
}) {
  return (
    <label className={`block text-sm ${className}`}>
      <span className="font-medium text-slate-700">{label}</span>
      <input
        type={type}
        value={value}
        required={required}
        autoComplete={autoComplete}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        className="mt-1 block w-full rounded-lg border border-slate-200 px-3 py-2 outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-500/15"
      />
      {hint && <span className="mt-1 block text-xs text-slate-500">{hint}</span>}
    </label>
  )
}
