import { useState } from 'react'
import { useCreateWorkspace } from '../api/auth'
import { useWorkspace } from '../workspace/WorkspaceContext'

export function WorkspaceSwitcher() {
  const { workspaces, active, setActiveId } = useWorkspace()
  const create = useCreateWorkspace()
  const [adding, setAdding] = useState(false)
  const [name, setName] = useState('')

  return (
    <div className="mb-6">
      <label className="block text-xs font-medium uppercase tracking-wide text-slate-500" htmlFor="ws">
        Workspace
      </label>
      <select
        id="ws"
        value={active?.id ?? ''}
        onChange={(e) => setActiveId(e.target.value)}
        disabled={!workspaces}
        className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
      >
        {!workspaces && <option>Loading…</option>}
        {workspaces?.map((w) => (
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
                setActiveId(ws.id)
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
            aria-label="New workspace name"
            className="min-w-0 flex-1 rounded-md border border-slate-300 px-2 py-1 text-sm"
          />
          <button type="submit" disabled={create.isPending} className="rounded-md bg-blue-900 px-2 text-sm text-white">
            Add
          </button>
          <button type="button" onClick={() => setAdding(false)} aria-label="Cancel" className="px-1 text-sm text-slate-500">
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
