import { useState } from 'react'
import { Link, useNavigate, useLocation } from 'react-router-dom'
import api from '../api'
import { useAuth } from '../context/AuthContext'
import { useKeystroke, extractFeatures, solvePow } from '../hooks/useKeystroke'
import Alert from '../components/Alert'

export default function Login() {
  const { refreshUser } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const keystroke = useKeystroke()

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [blockedUntil, setBlockedUntil] = useState(null)
  const [busy, setBusy] = useState(false)
  const [stage, setStage] = useState('idle') // idle | verifying | signing-in

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setBlockedUntil(null)
    setBusy(true)
    try {
      const events = keystroke.getEvents()
      const sample = extractFeatures(events)

      setStage('verifying')
      const nonce = await solvePow(sample, email.trim().toLowerCase(), 4)

      setStage('signing-in')
      const { data } = await api.post('/api/auth/login', {
        email, password,
        keystroke: { events },
        pow_nonce: nonce,
      })
      await refreshUser()
      const dest = location.state?.from?.pathname || '/dashboard'
      navigate(dest, { replace: true })
    } catch (err) {
      const res = err.response?.data
      setError(res?.error || 'Something went wrong. Please try again.')
      if (res?.blocked_until) setBlockedUntil(res.blocked_until)
      keystroke.reset()
    } finally {
      setBusy(false)
      setStage('idle')
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-card">
        <div className="auth-head">
          <h1 style={{ fontSize: 26 }}>Welcome back</h1>
          <p className="text-dim text-sm">Sign in to manage your campaigns and donations.</p>
        </div>

        <div className="card card-pad">
          {error && (
            <Alert type="danger">
              {error}
              {blockedUntil && (
                <div className="text-sm mt-8">
                  Blocked until <strong>{new Date(blockedUntil).toLocaleString()}</strong>.
                  Check your dashboard notifications once unblocked.
                </div>
              )}
            </Alert>
          )}

          <form onSubmit={handleSubmit}>
            <div className="field">
              <label>Email address</label>
              <input
                type="email" required value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="email"
              />
            </div>
            <div className="field">
              <label>Password</label>
              <input
                type="password" required value={password}
                onChange={(e) => setPassword(e.target.value)}
                {...keystroke.bind()}
                autoComplete="current-password"
              />
            </div>

            <button type="submit" className="btn btn-primary btn-block" disabled={busy}>
              {busy && <span className="spinner" />}
              {stage === 'verifying' ? 'Verifying security proof…' : stage === 'signing-in' ? 'Signing in…' : 'Sign In'}
            </button>
          </form>

          <div className="security-note">
            <span>🔒</span>
            <span>Your typing rhythm is analyzed on every login as a second security
              factor, alongside a proof-of-work check that slows down automated login
              attempts. This never sees or stores your actual password.</span>
          </div>
        </div>

        <p className="auth-switch">
          Don't have an account? <Link to="/register" style={{ color: 'var(--ink)', fontWeight: 600 }}>Create one</Link>
        </p>
      </div>
    </div>
  )
}
