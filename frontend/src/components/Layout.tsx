import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useMatch, useNavigate, useSearchParams } from 'react-router-dom'
import { useMe } from '../api/auth'
import { useChats } from '../api/chats'
import { useConnections } from '../api/connections'
import { session } from '../api/client'
import type { Chat, Role } from '../api/types'
import { useMediaQuery } from '../lib/useMediaQuery'
import { useWorkspace } from '../workspace/WorkspaceContext'
import { HealthBadge } from './HealthBadge'
import { Icon, type IconName } from './icons'
import { SidebarContext, useSidebar } from './sidebarContext'
import { IconButton } from './ui'
import { WorkspaceSwitcher } from './WorkspaceSwitcher'

const nav: { to: string; label: string; icon: IconName; minRole?: Role }[] = [
  { to: '/connections', label: 'Connections', icon: 'connections' },
  { to: '/schema', label: 'Schema', icon: 'schema' },
  { to: '/history', label: 'Query log', icon: 'history' },
  { to: '/audit', label: 'Audit log', icon: 'audit', minRole: 'admin' },
]

const PINNED_KEY = 'sidebar-open'

export function Wordmark({ tone = 'dark' }: { tone?: 'light' | 'dark' }) {
  return (
    <div className={`flex items-baseline gap-1.5 ${tone === 'light' ? 'text-white' : 'text-ink'}`}>
      <span className="text-[15px] font-semibold tracking-[-0.01em]">Universal AI</span>
      <span
        className={`rounded-md px-1 font-mono text-[12px] font-medium ${
          tone === 'light' ? 'bg-white/15 text-white' : 'bg-brand-600 text-on-brand'
        }`}
      >
        SQL
      </span>
    </div>
  )
}

/**
 * App shell. On wide screens the sidebar is a column that collapses to nothing (the choice is
 * remembered); on narrow screens it is a sheet over the page with a scrim. Either way it
 * slides in from and out to the left, along the same path.
 */
export function Layout() {
  const wide = useMediaQuery('(min-width: 1024px)')
  const [pinned, setPinned] = useState(() => localStorage.getItem(PINNED_KEY) !== 'false')
  const [sheet, setSheet] = useState(false)
  const isAsk = Boolean(useMatch('/ask'))

  const open = wide ? pinned : sheet
  const toggle = () => {
    if (wide) {
      localStorage.setItem(PINNED_KEY, String(!pinned))
      setPinned(!pinned)
    } else {
      setSheet(!sheet)
    }
  }
  const closeSheet = () => {
    if (!wide) setSheet(false)
  }

  return (
    <SidebarContext.Provider value={{ open, toggle }}>
      <div className="flex h-full overflow-hidden">
        {/* Wide: a column whose width animates. Narrow: a fixed sheet that slides. */}
        <div
          className={
            wide
              ? `shrink-0 overflow-hidden transition-[width] duration-300 ease-fluid ${open ? 'w-[17rem]' : 'w-0'}`
              : `fixed inset-y-0 left-0 z-40 w-[min(19rem,86vw)] shadow-2xl transition-transform duration-300 ease-fluid ${
                  open ? 'translate-x-0' : '-translate-x-full shadow-none'
                }`
          }
          inert={!open}
        >
          <Sidebar onNavigate={closeSheet} />
        </div>
        {!wide && (
          <div
            aria-hidden
            onClick={closeSheet}
            className={`fixed inset-0 z-30 bg-black/60 transition-opacity duration-300 ${
              open ? 'opacity-100' : 'pointer-events-none opacity-0'
            }`}
          />
        )}

        <main className="relative min-w-0 flex-1 overflow-auto bg-canvas">
          {isAsk ? (
            <Outlet />
          ) : (
            <>
              {!open && (
                <div className="material sticky top-0 z-20 flex h-12 items-center gap-2 bg-canvas/80 px-3 backdrop-blur-xl">
                  <SidebarToggle />
                  <Wordmark />
                </div>
              )}
              <div className="mx-auto max-w-6xl px-5 py-8 md:px-10 md:py-10">
                <Outlet />
              </div>
            </>
          )}
        </main>
      </div>
    </SidebarContext.Provider>
  )
}

export function SidebarToggle() {
  const { open, toggle } = useSidebar()
  return (
    <IconButton label={open ? 'Hide sidebar' : 'Show sidebar'} onClick={toggle} aria-expanded={open}>
      <Icon name="sidebar" className="h-[18px] w-[18px]" />
    </IconButton>
  )
}

function Sidebar({ onNavigate }: { onNavigate: () => void }) {
  const me = useMe()
  const { can } = useWorkspace()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const location = useLocation()

  const logout = () => {
    session.clear()
    qc.clear()
    navigate('/login', { replace: true })
  }

  return (
    <aside aria-label="Sidebar" className="flex h-full w-[17rem] flex-col bg-paper">
      <div className="flex h-14 shrink-0 items-center justify-between pr-2 pl-4">
        <Link to="/ask" onClick={onNavigate} aria-label="Universal AI SQL home">
          <Wordmark />
        </Link>
        <SidebarToggle />
      </div>

      <div className="px-3">
        <Link
          to="/ask"
          onClick={onNavigate}
          className="flex items-center gap-2.5 rounded-xl bg-fill px-3 py-2 text-sm font-medium text-ink shadow-[0_0_0_0.5px_rgba(255,255,255,0.1),0_1px_2px_rgba(0,0,0,0.3)] transition-transform duration-150 active:scale-[0.98]"
        >
          <Icon name="compose" className="h-[18px] w-[18px] text-brand-600" />
          New chat
        </Link>
      </div>

      <nav aria-label="Main" className="mt-3 flex flex-col px-3">
        {nav
          .filter((n) => !n.minRole || can(n.minRole))
          .map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              onClick={onNavigate}
              className={({ isActive }) =>
                `flex items-center gap-2.5 rounded-lg px-3 py-1.5 text-sm transition-colors ${
                  isActive ? 'bg-white/[0.08] font-medium text-ink' : 'text-slate-700 hover:bg-white/[0.05]'
                }`
              }
            >
              <Icon name={n.icon} className="h-[17px] w-[17px] text-slate-500" />
              {n.label}
            </NavLink>
          ))}
      </nav>

      <ChatHistory onNavigate={onNavigate} activePath={location.pathname} />

      <div className="shrink-0 border-t border-white/[0.06] px-3 pt-3 pb-3">
        <WorkspaceSwitcher />
        {me.data && (
          <div className="mt-2 flex items-center gap-2.5 rounded-lg px-2 py-1.5">
            <span
              aria-hidden
              className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-slate-200 text-xs font-semibold text-ink"
            >
              {initials(me.data.full_name)}
            </span>
            <div className="min-w-0 flex-1 leading-tight">
              <div className="truncate text-sm font-medium">{me.data.full_name}</div>
              <HealthBadge />
            </div>
            <IconButton label="Sign out" onClick={logout}>
              <Icon name="signout" />
            </IconButton>
          </div>
        )}
      </div>
    </aside>
  )
}

/** Your chats, newest first, grouped by when you last used them. */
function ChatHistory({ onNavigate, activePath }: { onNavigate: () => void; activePath: string }) {
  const chats = useChats()
  const connections = useConnections()
  // Only worth naming the database when there is more than one.
  const dbNames = (connections.data?.length ?? 0) > 1 ? new Map(connections.data?.map((c) => [c.id, c.name])) : null
  const [params] = useSearchParams()
  const activeId = activePath === '/ask' ? params.get('chat') : null
  const groups = groupByAge(chats.data ?? [])

  return (
    <div className="mt-5 min-h-0 flex-1 overflow-y-auto px-3 pb-3">
      <h2 className="px-3 pb-1 text-xs font-semibold tracking-normal text-slate-500">Chats</h2>
      {chats.data?.length === 0 && <p className="px-3 py-1 text-sm text-slate-500">Questions you ask will appear here.</p>}
      {groups.map(([label, items]) => (
        <section key={label} aria-label={label} className="mt-2">
          <h3 className="px-3 py-1 text-[11px] font-medium tracking-normal text-slate-400">{label}</h3>
          <ul>
            {items.map((c) => (
              <li key={c.id}>
                <Link
                  to={`/ask?connection=${c.connection_id}&chat=${c.id}`}
                  onClick={onNavigate}
                  aria-current={c.id === activeId ? 'page' : undefined}
                  className={`block rounded-lg px-3 py-1.5 text-sm transition-colors ${
                    c.id === activeId ? 'bg-white/[0.08] font-medium text-ink' : 'text-slate-700 hover:bg-white/[0.05]'
                  }`}
                >
                  <span className="block truncate">{c.title}</span>
                  {dbNames && (
                    <span className="block truncate text-[11px] font-normal text-slate-500">
                      {dbNames.get(c.connection_id) ?? 'deleted connection'}
                    </span>
                  )}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  )
}

function groupByAge(chats: Chat[]): [string, Chat[]][] {
  const startOfToday = new Date()
  startOfToday.setHours(0, 0, 0, 0)
  const today = startOfToday.getTime()
  const week = today - 6 * 86_400_000
  const buckets: Record<string, Chat[]> = { Today: [], 'Previous 7 days': [], Older: [] }
  for (const c of chats) {
    const t = new Date(c.updated_at).getTime()
    buckets[t >= today ? 'Today' : t >= week ? 'Previous 7 days' : 'Older'].push(c)
  }
  return Object.entries(buckets).filter(([, items]) => items.length > 0)
}

function initials(name: string): string {
  return (
    name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((p) => p[0]?.toUpperCase())
      .join('') || '?'
  )
}
