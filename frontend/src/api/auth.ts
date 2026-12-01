import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, session } from './client'
import type { User, Workspace } from './types'

type TokenOut = { access_token: string; token_type: 'bearer' }

export const authKeys = {
  me: ['me'] as const,
  workspaces: ['workspaces'] as const,
}

export function useMe(enabled = true) {
  return useQuery({
    queryKey: authKeys.me,
    queryFn: () => api<User>('/api/auth/me'),
    enabled,
    retry: false,
    staleTime: 5 * 60_000,
  })
}

export function useWorkspaces(enabled = true) {
  return useQuery({
    queryKey: authKeys.workspaces,
    queryFn: () => api<Workspace[]>('/api/workspaces'),
    enabled,
    staleTime: 60_000,
  })
}

export function useLogin() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { email: string; password: string }) =>
      api<TokenOut>('/api/auth/login', { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: (data) => {
      session.clear()
      session.setToken(data.access_token)
      qc.clear() // drop anything cached for a previous user
    },
  })
}

export function useRegister() {
  return useMutation({
    mutationFn: (body: { email: string; password: string; full_name: string }) =>
      api<User>('/api/auth/register', { method: 'POST', body: JSON.stringify(body) }),
  })
}

export function useCreateWorkspace() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (name: string) =>
      api<Workspace>('/api/workspaces', { method: 'POST', body: JSON.stringify({ name }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: authKeys.workspaces }),
  })
}
