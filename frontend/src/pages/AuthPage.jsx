import { useState } from 'react'
import { supabase } from '../supabase'

export default function AuthPage() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [mode, setMode] = useState('sign-in')
  const [loading, setLoading] = useState(false)
  const [message, setMessage] = useState('')

  async function submit(event) {
    event.preventDefault()
    setLoading(true)
    setMessage('')
    try {
      if (!supabase) throw new Error('Authentication is not configured')
      const credentials = { email: email.trim(), password }
      const { error } =
        mode === 'sign-up'
          ? await supabase.auth.signUp(credentials)
          : await supabase.auth.signInWithPassword(credentials)
      if (error) throw error
      if (mode === 'sign-up') setMessage('Check your email to confirm your account.')
    } catch (error) {
      setMessage(error.message || 'Authentication failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <main className="min-h-screen grid place-items-center bg-base-200 p-6">
      <form onSubmit={submit} className="card w-full max-w-sm bg-base-100 shadow-xl">
        <div className="card-body">
          <h1 className="card-title text-2xl">MoodyBlues</h1>
          <p className="text-sm text-base-content/60">
            Sign in to your Azure operations workspace.
          </p>
          <label className="form-control mt-4">
            <span className="label-text mb-1">Email</span>
            <input
              className="input input-bordered"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </label>
          <label className="form-control">
            <span className="label-text mb-1">Password</span>
            <input
              className="input input-bordered"
              type="password"
              minLength="8"
              autoComplete={mode === 'sign-up' ? 'new-password' : 'current-password'}
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </label>
          {message && <div className="alert alert-info text-sm">{message}</div>}
          <button className="btn btn-primary mt-2" disabled={loading}>
            {loading ? 'Please wait…' : mode === 'sign-up' ? 'Create account' : 'Sign in'}
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => setMode(mode === 'sign-up' ? 'sign-in' : 'sign-up')}
          >
            {mode === 'sign-up' ? 'Already have an account?' : 'Create an account'}
          </button>
        </div>
      </form>
    </main>
  )
}
