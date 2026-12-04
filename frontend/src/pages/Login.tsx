import { useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useLogin } from '../api/auth'
import { session } from '../api/client'
import { AuthCard, Field } from '../components/AuthCard'

export function Login() {
  const navigate = useNavigate()
  const location = useLocation()
  const login = useLogin()
  const [email, setEmail] = useState((location.state as { email?: string } | null)?.email ?? '')
  const [password, setPassword] = useState('')
  const justRegistered = Boolean((location.state as { registered?: boolean } | null)?.registered)

  if (session.getToken()) return <Navigate to="/ask" replace />

  return (
    <AuthCard
      title="Sign in"
      subtitle={justRegistered ? 'Account created. Sign in to continue.' : 'Welcome back.'}
      error={login.error?.message ?? null}
      submitting={login.isPending}
      submitLabel="Sign in"
      onSubmit={() => login.mutate({ email, password }, { onSuccess: () => navigate('/ask', { replace: true }) })}
      footer={
        <>
          No account?{' '}
          <Link to="/register" className="font-medium text-brand-800 hover:underline">
            Create one
          </Link>
        </>
      }
    >
      <Field label="Email" type="email" value={email} onChange={setEmail} autoComplete="email" />
      <Field label="Password" type="password" value={password} onChange={setPassword} autoComplete="current-password" />
    </AuthCard>
  )
}
