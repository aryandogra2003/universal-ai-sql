import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useMe } from '../api/auth'
import { LOGOUT_EVENT, session } from '../api/client'

/** Guards every app page: no token -> /login. A 401 anywhere (expired token) also lands here. */
export function RequireAuth() {
  const location = useLocation()
  const qc = useQueryClient()
  const [hasToken, setHasToken] = useState(() => Boolean(session.getToken()))
  const me = useMe(hasToken)

  useEffect(() => {
    const onLogout = () => {
      qc.clear()
      setHasToken(false)
    }
    window.addEventListener(LOGOUT_EVENT, onLogout)
    return () => window.removeEventListener(LOGOUT_EVENT, onLogout)
  }, [qc])

  if (!hasToken) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  if (me.isPending) {
    return <div className="flex h-full items-center justify-center text-sm text-slate-500">Loading…</div>
  }
  if (me.isError) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 text-sm text-slate-600">
        <div>Couldn't load your account: {me.error.message}</div>
        <button className="rounded-md border border-slate-300 px-3 py-1.5 hover:bg-slate-100" onClick={() => me.refetch()}>
          Retry
        </button>
      </div>
    )
  }
  return <Outlet />
}
