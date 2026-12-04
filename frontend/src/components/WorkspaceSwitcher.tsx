import { useState } from 'react'
import { useCreateWorkspace } from '../api/auth'
import { useWorkspace } from '../workspace/WorkspaceContext'

export function WorkspaceSwitcher() {
  const { workspaces, active, setActiveId } = useWorkspace()
  const create = useCreateWorkspace()
  const [adding, setAdding] = useState(false)
  const [name, setName] = useState('')

  if (adding) {
    return (
      <form
        className="flex gap-1.5 px-1"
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
          onKeyDown={(e) => e.key === 'Escape' && setAdding(false)}
          placeholder="Workspace name"
          aria-label="New workspace name"
          className="min-w-0 flex-1 rounded-lg bg-canvas px-2.5 py-1.5 text-sm shadow-[0_0_0_0.5px_rgba(255,255,255,0.1)] outline-none focus:shadow-[0_0_0_2px_var(--color-brand-500)]"
        />
        <button
          type="submit"
          disabled={create.isPending}
          className="rounded-lg bg-brand-600 px-2.5 text-sm font-medium text-on-brand transition-transform active:scale-[0.97]"
        >
          Create
        </button>
        {create.error && <div className="mt-1 text-xs text-red-400">{create.error.message}</div>}
      </form>
    )
  }

  return (
    <div className="flex items-center gap-1">
      <label className="sr-only" htmlFor="ws">
        Workspace
      </label>
      <select
        id="ws"
        value={active?.id ?? ''}
        onChange={(e) => {
          if (e.target.value === '__new') setAdding(true)
          else setActiveId(e.target.value)
        }}
        disabled={!workspaces}
        title={active ? `Your role: ${active.role}` : undefined}
        className="min-w-0 flex-1 cursor-pointer truncate rounded-lg bg-transparent px-2 py-1.5 text-sm font-medium text-slate-700 hover:bg-white/[0.04]"
      >
        {!workspaces && <option>Loading</option>}
        {workspaces?.map((w) => (
          <option key={w.id} value={w.id}>
            {w.name}
          </option>
        ))}
        <option value="__new">New workspace…</option>
      </select>
      {active && <span className="shrink-0 pr-2 text-xs text-slate-400">{active.role}</span>}
    </div>
  )
}
