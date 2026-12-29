import { useEffect, useRef, useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import api from '../api'
import { useAuth } from '../context/AuthContext'
import { useKeystroke, solvePow } from '../hooks/useKeystroke'
import Alert from '../components/Alert'
import PasswordField from '../components/PasswordField'
import { useToast } from '../components/ui'

export default function Register() {
  const { user } = useAuth()
  const { showToast } = useToast()
  const navigate = useNavigate()
  const keystroke = useKeystroke()
  const redirectTimerRef = useRef(null)

  useEffect(() => {
    return () => {
      if (redirectTimerRef.current) clearTimeout(redirectTimerRef.current)
    }
  }, [])

  const [form, setForm] = useState({ username: '', email: '', password: '', confirm: '' })
  const [powDifficulty, setPowDifficulty] = useState(4)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [busy, setBusy] = useState(false)
  const [stage, setStage] = useState('idle')

  useEffect(() => {
    api.get('/api/auth/config')
      .then(({ data }) => {
        if (typeof data.pow_difficulty === 'number') setPowDifficulty(data.pow_difficulty)
      })
      .catch(() => {})
  }, [])

  if (user && !busy) {
    return <Navigate to="/dashboard" replace />
  }

  const update = (k) => (e) => {
    const val = e.target.value
    setForm((prev) => ({ ...prev, [k]: val }))
    if (k === 'password' && val === '') keystroke.reset()
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setSuccess('')

    if (form.password !== form.confirm) {
      setError('Passwords do not match.')
      return
    }
    if (form.password.length < 6) {
      setError('Password must be at least 6 characters.')
      return
    }

    setBusy(true)
    try {
      const normalizedEmail = form.email.trim().toLowerCase()
      const sample = keystroke.getFeatures()

      setStage('verifying')
      const nonce = await solvePow(sample, normalizedEmail, powDifficulty)

      setStage('creating')
      await api.post('/api/auth/register', {
        username: form.username.trim(),
        email: normalizedEmail,
        password: form.password,
        keystroke: { features: sample },
        pow_nonce: nonce,
      })
      setSuccess('Account created! Your typing pattern was saved as your security baseline. Redirecting to login…')
      showToast({
        type: 'success',
        title: 'Account created',
        message: 'Biometric typing baseline enrolled securely.',
      })
      redirectTimerRef.current = setTimeout(() => navigate('/login'), 1600)
    } catch (err) {
      setError(err.response?.data?.error || 'Something went wrong. Please try again.')
      keystroke.reset()
    } finally {
      setBusy(false)
      setStage('idle')
    }
  }

  const hasAccountInfo = form.username.trim().length >= 2 && form.email.includes('@')
  const hasMinPassword = form.password.length >= 6
  const passwordsMatch = form.confirm.length > 0 && form.password === form.confirm
  const timingCount = keystroke.getFeatures().key_count

  return (
    <div className="auth-page">
      <div className="auth-card">
        <div className="auth-head">
          <div style={{ marginBottom: 10 }}>
            <span className="badge badge-violet">Create Protected Account</span>
          </div>
          <h1 style={{ fontSize: 28 }}>Join CrowdShield AI</h1>
          <p className="text-dim text-sm">Enroll with privacy-preserving keystroke dynamics and verified INR checkout.</p>
        </div>

        <div className="glass-card card-pad">
          {error && <Alert type="danger">{error}</Alert>}
          {success && <Alert type="success">{success}</Alert>}

          <form onSubmit={handleSubmit}>
            <div className="field">
              <label htmlFor="register-username">Username</label>
              <input
                id="register-username"
                type="text"
                required
                value={form.username}
                onChange={update('username')}
                autoComplete="username"
                placeholder="Choose a public creator/donor handle"
              />
            </div>

            <div className="field">
              <label htmlFor="register-email">Email address</label>
              <input
                id="register-email"
                type="email"
                required
                value={form.email}
                onChange={update('email')}
                autoComplete="email"
                placeholder="you@example.com"
              />
            </div>

            <PasswordField
              id="register-password"
              label="Password"
              value={form.password}
              onChange={update('password')}
              autoComplete="new-password"
              keystrokeBind={keystroke.bind()}
            />
            <div className="field-hint" style={{ marginTop: -12, marginBottom: 16 }}>
              Type naturally — your timing metrics form your login baseline without storing raw characters.
            </div>

            <PasswordField
              id="register-confirm"
              label="Confirm password"
              value={form.confirm}
              onChange={update('confirm')}
              autoComplete="new-password"
            />

            <div className="security-note" style={{ flexDirection: 'column', gap: 6, marginTop: 0, marginBottom: 18 }}>
              <div className="flex-between w-full">
                <span className="text-sm" style={{ fontWeight: 600, color: 'var(--ink)' }}>Enrollment Readiness</span>
                <span className={`badge ${timingCount > 0 ? 'badge-verified' : 'badge-neutral'}`}>
                  {timingCount > 0 ? `${timingCount} rhythm samples` : 'Waiting for typing'}
                </span>
              </div>
              <div className="text-sm text-dim">
                {hasAccountInfo ? '✓' : '○'} Username & email · {hasMinPassword ? '✓' : '○'} 6+ character password · {passwordsMatch ? '✓' : '○'} Password confirmation match
              </div>
            </div>

            <button type="submit" className="btn btn-primary btn-block" disabled={busy}>
              {busy && <span className="spinner" />}
              {stage === 'verifying' ? 'Solving security proof…' : stage === 'creating' ? 'Creating account…' : 'Create Account'}
            </button>
          </form>
        </div>

        <p className="auth-switch">
          Already have an account? <Link to="/login" style={{ color: 'var(--forest)', fontWeight: 700 }}>Sign in →</Link>
        </p>
      </div>
    </div>
  )
}
