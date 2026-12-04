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
import type { Connection, ConnectionCreate, Dialect } from '../api/types'
import { Button, EmptyState, Notice, PageHeader } from '../components/ui'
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
    <li className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="font-medium">{c.name}</span>
            <span className="rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-600">{c.dialect}</span>
          </div>
          <div className="mt-1 truncate font-mono text-xs text-slate-500">
            {c.dialect === 'sqlite' ? c.database : `${c.username}@${c.host}:${c.port}/${c.database}`}
          </div>
          <div className="mt-1 text-xs text-slate-500">
            {c.schema_synced_at ? `Schema synced ${formatDateTime(c.schema_synced_at)}` : 'Schema never synced'}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {c.schema_synced_at && (
            <Link to={`/schema?connection=${c.id}`} className="text-sm font-medium text-blue-800 hover:underline">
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

const EMPTY: ConnectionCreate = {
  name: '',
  dialect: 'postgres',
  host: '',
  port: 5432,
  database: '',
  username: '',
  password: '',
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
}

function ConnectionForm({ onDone }: { onDone: () => void }) {
  const [form, setForm] = useState<ConnectionCreate>(EMPTY)
  const status = useSystemStatus()
  const available = new Set(status.data?.dialects ?? ['postgres'])
  const isFile = form.dialect === 'sqlite'
  const test = useTestConnection()
  const create = useCreateConnection()
  const sync = useSyncSchema()

  const set = <K extends keyof ConnectionCreate>(key: K, value: ConnectionCreate[K]) => {
    setForm((f) => ({ ...f, [key]: value }))
    test.reset() // a test result only applies to the details it was run with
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
      className="mb-6 rounded-xl border border-slate-200 bg-white p-5"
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
            className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-3 py-2"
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
            <TextField className="sm:col-span-4" label="Host" value={form.host} onChange={(v) => set('host', v)} />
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
            {test.data.ok && ` · ${Math.round(test.data.latency_ms)} ms`}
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
}: {
  label: string
  value: string
  onChange: (v: string) => void
  type?: string
  className?: string
  autoComplete?: string
  required?: boolean
  hint?: string
}) {
  return (
    <label className={`block text-sm ${className}`}>
      <span className="font-medium text-slate-700">{label}</span>
      <input
        type={type}
        value={value}
        required={required}
        autoComplete={autoComplete}
        onChange={(e) => onChange(e.target.value)}
        className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-100"
      />
      {hint && <span className="mt-1 block text-xs text-slate-500">{hint}</span>}
    </label>
  )
}
