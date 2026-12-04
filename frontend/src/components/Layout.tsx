import { useQueryClient } from '@tanstack/react-query'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useMe } from '../api/auth'
import { session } from '../api/client'
import type { Role } from '../api/types'
import { useWorkspace } from '../workspace/WorkspaceContext'
import { HealthBadge } from './HealthBadge'
import { WorkspaceSwitcher } from './WorkspaceSwitcher'

const nav: { to: string; label: string; icon: string; minRole?: Role }[] = [
  { to: '/ask', label: 'Ask', icon: '💬' },
  { to: '/history', label: 'History', icon: '🕘' },
  { to: '/connections', label: 'Connections', icon: '🔌' },
  { to: '/schema', label: 'Schema', icon: '🗂️' },
  { to: '/audit', label: 'Audit log', icon: '🛡️', minRole: 'admin' },
]

export function Layout() {
  const me = useMe()
  const { can } = useWorkspace()
  const qc = useQueryClient()
  const navigate = useNavigate()

  const logout = () => {
    session.clear()
    qc.clear()
    navigate('/login', { replace: true })
  }

  return (
    <div className="flex h-full">
      <aside className="flex w-60 shrink-0 flex-col border-r border-slate-200 bg-white p-4">
        <div className="mb-6">
          <div className="text-lg font-bold text-blue-900">Universal AI SQL</div>
          <div className="text-xs text-slate-500">Natural language → SQL → insight</div>
        </div>
        <WorkspaceSwitcher />
        <nav className="flex flex-1 flex-col gap-1">
          {nav.filter((n) => !n.minRole || can(n.minRole)).map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              className={({ isActive }) =>
                `flex items-center gap-2 rounded-md px-3 py-2 text-sm ${
                  isActive ? 'bg-blue-50 font-medium text-blue-900' : 'text-slate-700 hover:bg-slate-100'
                }`
              }
            >
              <span aria-hidden>{n.icon}</span>
              {n.label}
            </NavLink>
          ))}
        </nav>
        {me.data && (
          <div className="mb-3 flex items-center justify-between gap-2 text-sm">
            <div className="min-w-0">
              <div className="truncate font-medium">{me.data.full_name}</div>
              <div className="truncate text-xs text-slate-500">{me.data.email}</div>
            </div>
            <button onClick={logout} className="shrink-0 text-xs font-medium text-slate-600 hover:text-red-700">
              Sign out
            </button>
          </div>
        )}
        <HealthBadge />
      </aside>
      <main className="flex-1 overflow-auto p-8">
        <Outlet />
      </main>
    </div>
  )
}
