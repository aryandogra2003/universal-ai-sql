import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useWorkspaces } from '../api/auth'
import { session } from '../api/client'
import type { Role, Workspace } from '../api/types'

const ROLE_RANK: Record<Role, number> = { viewer: 0, analyst: 1, admin: 2, owner: 3 }

type WorkspaceState = {
  workspaces: Workspace[] | undefined
  active: Workspace | undefined
  setActiveId: (id: string) => void
  /** True if the current role is at least `min` (mirrors the backend's require_role). */
  can: (min: Role) => boolean
}

const WorkspaceCtx = createContext<WorkspaceState | null>(null)

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const workspaces = useWorkspaces()
  const [selected, setSelected] = useState(session.getWorkspaceId())

  const list = workspaces.data
  // Fall back to the first workspace if none is stored, or the stored one is gone.
  const active = list?.find((w) => w.id === selected) ?? list?.[0]

  useEffect(() => {
    if (active) session.setWorkspaceId(active.id)
  }, [active])

  const value = useMemo<WorkspaceState>(
    () => ({
      workspaces: list,
      active,
      setActiveId: setSelected,
      can: (min) => (active ? ROLE_RANK[active.role] >= ROLE_RANK[min] : false),
    }),
    [list, active],
  )
  return <WorkspaceCtx.Provider value={value}>{children}</WorkspaceCtx.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useWorkspace(): WorkspaceState {
  const ctx = useContext(WorkspaceCtx)
  if (!ctx) throw new Error('useWorkspace must be used inside <WorkspaceProvider>')
  return ctx
}
