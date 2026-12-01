import { mockFetch } from './mock'

export const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'
export const USE_MOCK = import.meta.env.VITE_USE_MOCK === 'true'

/**
 * Endpoints the real backend already implements. These always hit the backend,
 * even in mock mode. Grows as backend modules are finished.
 */
const LIVE_PREFIXES = [
  '/api/health', // Module 0
  '/api/auth', // Module 2
  '/api/workspaces', // Module 2
]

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

export const isLive = (path: string) => LIVE_PREFIXES.some((p) => path.startsWith(p))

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

/** Small fetch wrapper: adds auth + workspace headers, parses `{detail}` errors. */
export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  if (USE_MOCK && !isLive(path)) return mockFetch<T>(path, init)

  const headers = new Headers(init.headers)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const token = session.getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const ws = session.getWorkspaceId()
  if (ws) headers.set('X-Workspace-Id', ws)

  let res: Response
  try {
    res = await fetch(`${API_URL}${path}`, { ...init, headers })
  } catch {
    throw new ApiError(0, `Cannot reach backend at ${API_URL}`)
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
