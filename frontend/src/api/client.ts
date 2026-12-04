/**
 * Backend base URL. Empty means "same origin" (production, behind the nginx proxy);
 * in development it points at the API server, e.g. http://localhost:8000.
 */
export const API_URL = (import.meta.env.VITE_API_URL ?? '').replace(/\/$/, '')

/** WebSocket URL for an API path, on the same host as API_URL (or this page). */
export function wsUrl(path: string): string {
  const base = API_URL || window.location.origin
  return base.replace(/^http/, 'ws') + path
}

// --- Session storage --------------------------------------------------------
const TOKEN_KEY = 'token'
const WORKSPACE_KEY = 'workspace_id'

export const session = {
  getToken: () => localStorage.getItem(TOKEN_KEY),
  setToken: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  getWorkspaceId: () => localStorage.getItem(WORKSPACE_KEY),
  setWorkspaceId: (id: string) => localStorage.setItem(WORKSPACE_KEY, id),
  clear: () => {
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(WORKSPACE_KEY)
  },
}

/** Fired when the backend says our token is no longer valid; RequireAuth listens. */
export const LOGOUT_EVENT = 'auth:logout'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

/** FastAPI validation errors (422) send `detail` as a list of {loc, msg}; flatten it. */
function formatDetail(detail: unknown): string | undefined {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((d: { loc?: unknown[]; msg?: string }) => {
        const field = d.loc?.filter((p) => p !== 'body').join('.')
        return field ? `${field}: ${d.msg}` : d.msg
      })
      .join('; ')
  }
  return undefined
}

type ApiOptions = {
  /** Workspace for the X-Workspace-Id header. Defaults to the stored active workspace. */
  workspaceId?: string | null
}

/** Small fetch wrapper: adds auth + workspace headers, parses `{detail}` errors. */
export async function api<T>(path: string, init: RequestInit = {}, opts: ApiOptions = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const token = session.getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const ws = opts.workspaceId ?? session.getWorkspaceId()
  if (ws) headers.set('X-Workspace-Id', ws)

  let res: Response
  try {
    res = await fetch(`${API_URL}${path}`, { ...init, headers })
  } catch {
    throw new ApiError(0, `Cannot reach the server${API_URL ? ` at ${API_URL}` : ''}`)
  }
  if (res.status === 204) return undefined as T
  const body = await res.json().catch(() => null)
  if (res.status === 401 && token) {
    session.clear()
    window.dispatchEvent(new Event(LOGOUT_EVENT))
  }
  if (!res.ok) throw new ApiError(res.status, formatDetail(body?.detail) ?? res.statusText)
  return body as T
}
