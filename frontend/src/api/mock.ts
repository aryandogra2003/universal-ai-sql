// Fake backend used while VITE_USE_MOCK=true. Grows as frontend steps are built.
import { ApiError } from './client'
import type { Health } from './types'

const delay = (ms: number) => new Promise((r) => setTimeout(r, ms))

export async function mockFetch<T>(path: string, init: RequestInit): Promise<T> {
  await delay(250)
  const method = (init.method ?? 'GET').toUpperCase()

  if (method === 'GET' && path === '/api/health') {
    const health: Health = { status: 'ok', db: 'ok' }
    return health as T
  }
  throw new ApiError(501, `Mock not implemented: ${method} ${path}`)
}
