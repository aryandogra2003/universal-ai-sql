import { useMemo, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useConnections, useSchema, useSyncSchema } from '../api/connections'
import type { Relation, Schema, Table } from '../api/types'
import { Button, EmptyState, Notice, PageHeader } from '../components/ui'
import { formatCount, formatDateTime } from '../lib/format'
import { useWorkspace } from '../workspace/WorkspaceContext'

const tableKey = (schema: string, name: string) => `${schema}.${name}`
const displayName = (schema: string, name: string) => (schema === 'public' ? name : `${schema}.${name}`)

export function SchemaBrowser() {
  const { can } = useWorkspace()
  const [params, setParams] = useSearchParams()
  const connections = useConnections()
  const sync = useSyncSchema()

  const connectionId = params.get('connection') ?? connections.data?.[0]?.id
  const connection = connections.data?.find((c) => c.id === connectionId)
  const schema = useSchema(connection?.id)

  const update = (next: Record<string, string | null>) => {
    const p = new URLSearchParams(params)
    for (const [k, v] of Object.entries(next)) {
      if (v === null) p.delete(k)
      else p.set(k, v)
    }
    setParams(p, { replace: true })
  }

  if (connections.data?.length === 0) {
    return (
      <div className="max-w-4xl">
        <PageHeader title="Schema" />
        <EmptyState title="No connections yet">
          <Link to="/connections" className="font-medium text-blue-800 hover:underline">
            Add a connection
          </Link>{' '}
          to browse its tables.
        </EmptyState>
      </div>
    )
  }

  return (
    <div className="flex h-full flex-col">
      <PageHeader
        title="Schema"
        subtitle={
          connection?.schema_synced_at
            ? `Last synced ${formatDateTime(connection.schema_synced_at)}`
            : 'Tables, columns and relationships discovered in the database.'
        }
        actions={
          <>
            <select
              aria-label="Connection"
              value={connection?.id ?? ''}
              onChange={(e) => update({ connection: e.target.value, table: null })}
              className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
            >
              {connections.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            {can('analyst') && connection && (
              <Button variant="primary" onClick={() => sync.mutate(connection.id)} disabled={sync.isPending}>
                {sync.isPending ? 'Syncing…' : 'Sync schema'}
              </Button>
            )}
          </>
        }
      />

      {sync.error && (
        <div className="mb-4">
          <Notice tone="error">{sync.error.message}</Notice>
        </div>
      )}
      {sync.data && !sync.data.changed && (
        <div className="mb-4">
          <Notice tone="info">No structural changes since the last sync.</Notice>
        </div>
      )}
      {(connections.isPending || schema.isPending) && connection !== undefined && (
        <div className="text-sm text-slate-500">Loading…</div>
      )}
      {schema.error && <Notice tone="error">{schema.error.message}</Notice>}

      {connection && !connection.schema_synced_at && !sync.isPending && (
        <EmptyState title="Schema not synced yet">
          {can('analyst') ? 'Run "Sync schema" to discover its tables.' : 'Ask an analyst to sync this connection.'}
        </EmptyState>
      )}

      {schema.data && schema.data.tables.length > 0 && (
        <Browser
          schema={schema.data}
          selected={params.get('table')}
          onSelect={(key) => update({ table: key })}
        />
      )}
    </div>
  )
}

function Browser({
  schema,
  selected,
  onSelect,
}: {
  schema: Schema
  selected: string | null
  onSelect: (key: string) => void
}) {
  const [filter, setFilter] = useState('')
  const tables = useMemo(() => {
    const q = filter.trim().toLowerCase()
    return q ? schema.tables.filter((t) => displayName(t.schema, t.name).toLowerCase().includes(q)) : schema.tables
  }, [schema.tables, filter])

  const current =
    schema.tables.find((t) => tableKey(t.schema, t.name) === selected) ?? schema.tables[0]

  return (
    <div className="flex min-h-0 flex-1 gap-4">
      <aside className="flex w-64 shrink-0 flex-col rounded-xl border border-slate-200 bg-white">
        <div className="border-b border-slate-200 p-2">
          <input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder={`Filter ${schema.tables.length} tables…`}
            aria-label="Filter tables"
            className="w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm"
          />
        </div>
        <ul className="flex-1 overflow-auto p-1">
          {tables.map((t) => {
            const key = tableKey(t.schema, t.name)
            const active = current && key === tableKey(current.schema, current.name)
            return (
              <li key={key}>
                <button
                  onClick={() => onSelect(key)}
                  className={`flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-sm ${
                    active ? 'bg-blue-50 font-medium text-blue-900' : 'text-slate-700 hover:bg-slate-100'
                  }`}
                >
                  <span className="truncate font-mono">{displayName(t.schema, t.name)}</span>
                  {t.row_estimate !== null && (
                    <span className="shrink-0 text-xs text-slate-400">{formatCount(t.row_estimate)}</span>
                  )}
                </button>
              </li>
            )
          })}
          {tables.length === 0 && <li className="p-2 text-sm text-slate-500">No matches</li>}
        </ul>
      </aside>

      {current && <TableDetail table={current} relations={schema.relations} onSelect={onSelect} />}
    </div>
  )
}

function TableDetail({
  table,
  relations,
  onSelect,
}: {
  table: Table
  relations: Relation[]
  onSelect: (key: string) => void
}) {
  const isFrom = (r: Relation) => r.from_schema === table.schema && r.from_table === table.name
  const isTo = (r: Relation) => r.to_schema === table.schema && r.to_table === table.name
  const outgoing = relations.filter(isFrom)
  const incoming = relations.filter(isTo)
  const fkByColumn = new Map(outgoing.map((r) => [r.from_column, r]))

  return (
    <section className="min-w-0 flex-1 overflow-auto rounded-xl border border-slate-200 bg-white p-5">
      <h2 className="font-mono text-lg font-semibold">{displayName(table.schema, table.name)}</h2>
      <div className="mt-1 text-sm text-slate-500">
        {table.columns.length} columns
        {table.row_estimate !== null && ` · ~${formatCount(table.row_estimate)} rows`}
      </div>
      {table.description && <p className="mt-2 text-sm text-slate-700">{table.description}</p>}

      <table className="mt-4 w-full text-left text-sm">
        <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
          <tr>
            <th className="py-2 pr-4 font-medium">Column</th>
            <th className="py-2 pr-4 font-medium">Type</th>
            <th className="py-2 pr-4 font-medium">Null</th>
            <th className="py-2 font-medium">Keys</th>
          </tr>
        </thead>
        <tbody>
          {table.columns.map((c) => {
            const fk = fkByColumn.get(c.name)
            return (
              <tr key={c.name} className="border-b border-slate-100 align-top">
                <td className="py-2 pr-4 font-mono">
                  {c.name}
                  {c.description && <div className="font-sans text-xs text-slate-500">{c.description}</div>}
                </td>
                <td className="py-2 pr-4 font-mono text-slate-600">{c.type}</td>
                <td className="py-2 pr-4 text-slate-600">{c.nullable ? 'yes' : 'no'}</td>
                <td className="py-2">
                  <div className="flex flex-wrap gap-1">
                    {c.is_primary_key && <Badge tone="amber">PK</Badge>}
                    {fk && (
                      <button onClick={() => onSelect(tableKey(fk.to_schema, fk.to_table))}>
                        <Badge tone="blue">
                          FK → {displayName(fk.to_schema, fk.to_table)}.{fk.to_column}
                        </Badge>
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>

      <RelationList
        title="References"
        empty="This table has no foreign keys."
        items={outgoing.map((r) => ({
          key: `${r.constraint_name}.${r.from_column}`,
          label: `${r.from_column} → ${displayName(r.to_schema, r.to_table)}.${r.to_column}`,
          target: tableKey(r.to_schema, r.to_table),
        }))}
        onSelect={onSelect}
      />
      <RelationList
        title="Referenced by"
        empty="No other table points to this one."
        items={incoming.map((r) => ({
          key: `${r.constraint_name}.${r.from_column}`,
          label: `${displayName(r.from_schema, r.from_table)}.${r.from_column} → ${r.to_column}`,
          target: tableKey(r.from_schema, r.from_table),
        }))}
        onSelect={onSelect}
      />
    </section>
  )
}

function RelationList({
  title,
  empty,
  items,
  onSelect,
}: {
  title: string
  empty: string
  items: { key: string; label: string; target: string }[]
  onSelect: (key: string) => void
}) {
  return (
    <div className="mt-6">
      <h3 className="text-xs font-medium uppercase tracking-wide text-slate-500">{title}</h3>
      {items.length === 0 ? (
        <p className="mt-2 text-sm text-slate-500">{empty}</p>
      ) : (
        <ul className="mt-2 flex flex-col gap-1">
          {items.map((i) => (
            <li key={i.key}>
              <button onClick={() => onSelect(i.target)} className="font-mono text-sm text-blue-800 hover:underline">
                {i.label}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Badge({ tone, children }: { tone: 'amber' | 'blue'; children: ReactNode }) {
  const styles = tone === 'amber' ? 'bg-amber-100 text-amber-800' : 'bg-blue-100 text-blue-800 hover:bg-blue-200'
  return <span className={`rounded px-1.5 py-0.5 font-mono text-xs ${styles}`}>{children}</span>
}

