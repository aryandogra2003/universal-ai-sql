import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { authKeys, useCreateWorkspace, useWorkspaces } from '../api/auth'
import { session } from '../api/client'

/**
 * Picks the active workspace. The choice lives in localStorage and is sent as the
 * X-Workspace-Id header on every request (see api/client.ts).
 */
export function WorkspaceSwitcher() {
  const qc = useQueryClient()
  const workspaces = useWorkspaces()
  const create = useCreateWorkspace()
  const [current, setCurrent] = useState(session.getWorkspaceId())
  const [adding, setAdding] = useState(false)
  const [name, setName] = useState('')

  const list = workspaces.data
  // Fall back to the first workspace if none is stored, or the stored one is gone.
  const activeId = list?.some((w) => w.id === current) ? current : (list?.[0]?.id ?? null)
  const active = list?.find((w) => w.id === activeId)

  // Keep localStorage (read by api/client.ts for the X-Workspace-Id header) in sync.
  useEffect(() => {
    if (!activeId || activeId === session.getWorkspaceId()) return
    session.setWorkspaceId(activeId)
    // Everything except "who am I" and "my workspaces" is workspace-scoped: refetch it.
    qc.invalidateQueries({
      predicate: (q) => q.queryKey[0] !== authKeys.me[0] && q.queryKey[0] !== authKeys.workspaces[0],
    })
  }, [activeId, qc])

  const select = (id: string) => setCurrent(id)

  return (
    <div className="mb-6">
      <label className="block text-xs font-medium uppercase tracking-wide text-slate-500" htmlFor="ws">
        Workspace
      </label>
      <select
        id="ws"
        value={activeId ?? ''}
        onChange={(e) => select(e.target.value)}
        disabled={!list}
        className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
      >
        {!list && <option>Loading…</option>}
        {list?.map((w) => (
          <option key={w.id} value={w.id}>
            {w.name}
          </option>
        ))}
      </select>
      {active && <div className="mt-1 text-xs text-slate-500">Your role: {active.role}</div>}

      {adding ? (
        <form
          className="mt-2 flex gap-1"
          onSubmit={(e) => {
            e.preventDefault()
            create.mutate(name, {
              onSuccess: (ws) => {
                select(ws.id)
                setName('')
                setAdding(false)
              },
            })
          }}
        >
          <input
            autoFocus
            required
            maxLength={100}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Workspace name"
            className="min-w-0 flex-1 rounded-md border border-slate-300 px-2 py-1 text-sm"
          />
          <button type="submit" disabled={create.isPending} className="rounded-md bg-blue-900 px-2 text-sm text-white">
            Add
          </button>
          <button type="button" onClick={() => setAdding(false)} className="px-1 text-sm text-slate-500">
            ✕
          </button>
        </form>
      ) : (
        <button onClick={() => setAdding(true)} className="mt-2 text-xs font-medium text-blue-800 hover:underline">
          + New workspace
        </button>
      )}
      {create.error && <div className="mt-1 text-xs text-red-600">{create.error.message}</div>}
    </div>
  )
}
