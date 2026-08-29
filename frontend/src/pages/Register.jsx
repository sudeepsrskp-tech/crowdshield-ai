import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import api from '../api'
import { useKeystroke, extractFeatures, solvePow } from '../hooks/useKeystroke'
import Alert from '../components/Alert'

export default function Register() {
  const navigate = useNavigate()
  const keystroke = useKeystroke()

  const [form, setForm] = useState({ username: '', email: '', password: '', confirm: '' })
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [busy, setBusy] = useState(false)
  const [stage, setStage] = useState('idle')

  const update = (k) => (e) => setForm({ ...form, [k]: e.target.value })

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
      const events = keystroke.getEvents()
      const sample = extractFeatures(events)

      setStage('verifying')
      const nonce = await solvePow(sample, form.email.trim().toLowerCase(), 4)

      setStage('creating')
      await api.post('/api/auth/register', {
        username: form.username, email: form.email, password: form.password,
        keystroke: { events },
        pow_nonce: nonce,
      })
      setSuccess('Account created! Your typing pattern was saved as your security baseline. Redirecting to login…')
      setTimeout(() => navigate('/login'), 1600)
    } catch (err) {
      setError(err.response?.data?.error || 'Something went wrong. Please try again.')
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
          <h1 style={{ fontSize: 26 }}>Create your account</h1>
          <p className="text-dim text-sm">Join thousands funding ideas with verified, transparent donations.</p>
        </div>

        <div className="card card-pad">
          {error && <Alert type="danger">{error}</Alert>}
          {success && <Alert type="success">{success}</Alert>}

          <form onSubmit={handleSubmit}>
            <div className="field">
              <label>Username</label>
              <input required value={form.username} onChange={update('username')} autoComplete="username" />
            </div>
            <div className="field">
              <label>Email address</label>
              <input type="email" required value={form.email} onChange={update('email')} autoComplete="email" />
            </div>
            <div className="field">
              <label>Password</label>
              <input
                type="password" required value={form.password} onChange={update('password')}
                {...keystroke.bind()}
                autoComplete="new-password"
              />
              <div className="field-hint">Type naturally — this rhythm becomes your login security baseline.</div>
            </div>
            <div className="field">
              <label>Confirm password</label>
              <input type="password" required value={form.confirm} onChange={update('confirm')} autoComplete="new-password" />
            </div>

            <button type="submit" className="btn btn-primary btn-block" disabled={busy}>
              {busy && <span className="spinner" />}
              {stage === 'verifying' ? 'Verifying security proof…' : stage === 'creating' ? 'Creating account…' : 'Create Account'}
            </button>
          </form>
        </div>

        <p className="auth-switch">
          Already have an account? <Link to="/login" style={{ color: 'var(--ink)', fontWeight: 600 }}>Sign in</Link>
        </p>
      </div>
    </div>
  )
}
