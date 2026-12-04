import { useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { useLogin, useRegister } from '../api/auth'
import { session } from '../api/client'
import { AuthCard, Field } from '../components/AuthCard'

export function Register() {
  const navigate = useNavigate()
  const register = useRegister()
  const login = useLogin()
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')

  if (session.getToken()) return <Navigate to="/ask" replace />

  const submit = () =>
    register.mutate(
      { email, password, full_name: fullName },
      {
        // Sign straight in after registering; fall back to the login page if that fails.
        onSuccess: () =>
          login.mutate(
            { email, password },
            {
              onSuccess: () => navigate('/ask', { replace: true }),
              onError: () => navigate('/login', { replace: true, state: { email, registered: true } }),
            },
          ),
      },
    )

  return (
    <AuthCard
      title="Create account"
      subtitle="You'll get a personal workspace to start in."
      error={register.error?.message ?? null}
      submitting={register.isPending || login.isPending}
      submitLabel="Create account"
      onSubmit={submit}
      footer={
        <>
          Already have an account?{' '}
          <Link to="/login" className="font-medium text-brand-800 hover:underline">
            Sign in
          </Link>
        </>
      }
    >
      <Field label="Full name" value={fullName} onChange={setFullName} autoComplete="name" />
      <Field label="Email" type="email" value={email} onChange={setEmail} autoComplete="email" />
      <Field
        label="Password"
        type="password"
        value={password}
        onChange={setPassword}
        autoComplete="new-password"
        hint="At least 8 characters."
      />
    </AuthCard>
  )
}
