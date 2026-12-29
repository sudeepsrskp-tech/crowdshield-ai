import { useEffect, useReducer, useRef, useState } from 'react'
import { Link, Navigate, useNavigate, useLocation } from 'react-router-dom'
import api from '../api'
import { useAuth } from '../context/AuthContext'
import { useKeystroke, EMPTY_FEATURES, solvePow } from '../hooks/useKeystroke'
import Alert from '../components/Alert'
import PasswordField from '../components/PasswordField'

const REASON_LABELS = {
  unusually_long_key_press: 'An unusually long key hold was detected',
  extended_typing_pauses: 'Extended pauses between keystrokes differed from your baseline',
  typing_rhythm_deviation: 'Overall typing cadence differed slightly from your enrolled profile',
}

export const initialLoginState = {
  error: '',
  isBlocked: false,
  blockedUntil: null,
  remainingSeconds: null,
  remainingAttempts: null,
  challenge: null,
  showPassword: false,
  busy: false,
  stage: 'idle', // idle | verifying | signing-in
}

export function loginReducer(state, action) {
  switch (action.type) {
    case 'TOGGLE_PASSWORD_VISIBILITY':
      return { ...state, showPassword: !state.showPassword }
    case 'SUBMIT_START':
      return { ...state, error: '', isBlocked: false, blockedUntil: null, remainingSeconds: null, remainingAttempts: null, busy: true, stage: 'verifying' }
    case 'SET_STAGE':
      return { ...state, stage: action.stage }
    case 'UNCERTAIN_CHALLENGE':
      return { ...state, challenge: action.challenge, error: '', isBlocked: false, blockedUntil: null, remainingSeconds: null, remainingAttempts: null }
    case 'LOGIN_SUCCESS':
      return { ...state, challenge: null, error: '', isBlocked: false, blockedUntil: null, remainingSeconds: null, remainingAttempts: null }
    case 'LOGIN_ERROR':
      return {
        ...state,
        error: action.error,
        isBlocked: Boolean(action.isBlocked),
        blockedUntil: action.blockedUntil || null,
        remainingSeconds: typeof action.remainingSeconds === 'number' ? action.remainingSeconds : null,
        remainingAttempts: action.remainingAttempts ?? null,
        challenge: null,
      }
    case 'CLEAR_CHALLENGE':
      return { ...state, challenge: null }
    case 'RESET_CHALLENGE':
      return { ...state, challenge: null, error: '', isBlocked: false, blockedUntil: null, remainingSeconds: null, remainingAttempts: null }
    case 'SUBMIT_END':
      return { ...state, busy: false, stage: 'idle' }
    default:
      return state
  }
}

export function formatRemainingLockout(blockedUntil, remainingSeconds = null) {
  let totalSecs = null
  if (typeof remainingSeconds === 'number' && Number.isFinite(remainingSeconds) && remainingSeconds >= 0) {
    totalSecs = remainingSeconds
  } else if (blockedUntil) {
    const ms = new Date(blockedUntil).getTime() - Date.now()
    if (!Number.isNaN(ms)) totalSecs = Math.max(0, Math.floor(ms / 1000))
  }
  if (totalSecs === null) return ''
  const totalMinutes = Math.max(1, Math.ceil(totalSecs / 60))
  const hours = Math.floor(totalMinutes / 60)
  const mins = totalMinutes % 60
  const parts = []
  if (hours > 0) parts.push(`${hours} hour${hours === 1 ? '' : 's'}`)
  if (mins > 0) parts.push(`${mins} minute${mins === 1 ? '' : 's'}`)
  return parts.join(' ')
}

export function BlockedSignInAlert({ isBlocked = false, blockedUntil = null, remainingSeconds = null }) {
  if (!isBlocked && !blockedUntil) return null
  const remainingText = formatRemainingLockout(blockedUntil, remainingSeconds)
  return (
    <Alert type="danger">
      <div>
        {remainingText ? (
          <>
            Your account is blocked. Remaining lockout time: <strong>{remainingText}</strong>.
          </>
        ) : (
          <>Your account is blocked. Please try again later.</>
        )}
      </div>
    </Alert>
  )
}

export async function performLoginSubmission({
  apiClient,
  solvePowFn,
  email,
  password,
  sample,
  powDifficulty,
  useFallback = false,
  fallbackToken = null,
  onStage = () => {},
}) {
  const normalizedEmail = email.trim().toLowerCase()
  const effectiveSample = useFallback ? { ...EMPTY_FEATURES } : sample

  onStage('verifying')
  const nonce = await solvePowFn(effectiveSample, normalizedEmail, powDifficulty)

  onStage('signing-in')
  const payload = {
    email: normalizedEmail,
    password,
    keystroke: { features: effectiveSample },
    pow_nonce: nonce,
  }
  if (useFallback && fallbackToken) {
    payload.use_fallback = true
    payload.fallback_token = fallbackToken
  }

  return apiClient.post('/api/auth/login', payload)
}

export default function Login() {
  const { user, refreshUser } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const keystroke = useKeystroke()
  const passwordInputRef = useRef(null)
  const submittingRef = useRef(false)

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [powDifficulty, setPowDifficulty] = useState(4)
  const [maxFailedAttempts, setMaxFailedAttempts] = useState(3)
  const [state, dispatch] = useReducer(loginReducer, initialLoginState)

  useEffect(() => {
    api.get('/api/auth/config')
      .then(({ data }) => {
        if (typeof data.pow_difficulty === 'number') setPowDifficulty(data.pow_difficulty)
        if (typeof data.max_failed_login_attempts === 'number') setMaxFailedAttempts(data.max_failed_login_attempts)
      })
      .catch(() => {})
  }, [])

  if (user && !state.busy) {
    return <Navigate to={location.state?.from?.pathname || '/dashboard'} replace />
  }

  const handlePasswordChange = (e) => {
    const val = e.target.value
    setPassword(val)
    if (val === '') {
      keystroke.reset()
      dispatch({ type: 'CLEAR_CHALLENGE' })
    }
  }

  const submitLogin = async ({ useFallback = false } = {}) => {
    if (submittingRef.current) return
    submittingRef.current = true
    dispatch({ type: 'SUBMIT_START' })
    try {
      const sample = useFallback ? { ...EMPTY_FEATURES } : keystroke.getFeatures()
      const { data, status } = await performLoginSubmission({
        apiClient: api,
        solvePowFn: solvePow,
        email,
        password,
        sample,
        powDifficulty,
        useFallback,
        fallbackToken: state.challenge?.fallbackToken,
        onStage: (stage) => dispatch({ type: 'SET_STAGE', stage }),
      })

      if (status === 202 || data?.biometric_status === 'uncertain') {
        dispatch({
          type: 'UNCERTAIN_CHALLENGE',
          challenge: {
            message: data.message,
            reasons: data.reasons || [],
            fallbackToken: data.fallback_token,
          },
        })
        keystroke.reset()
        return
      }

      dispatch({ type: 'LOGIN_SUCCESS' })
      keystroke.reset()
      await refreshUser()
      const dest = location.state?.from?.pathname || '/dashboard'
      navigate(dest, { replace: true })
    } catch (err) {
      const res = err.response?.data
      const blocked = err.response?.status === 403 || Boolean(res?.is_blocked)
      const remaining = typeof res?.remaining_attempts === 'number' ? res.remaining_attempts : null
      let errorMsg = res?.error || 'Something went wrong. Please try again.'
      if (!blocked && remaining !== null && !/remaining/i.test(errorMsg)) {
        const word = remaining === 1 ? 'attempt' : 'attempts'
        errorMsg = `${errorMsg} ${remaining} ${word} remaining.`
      }
      dispatch({
        type: 'LOGIN_ERROR',
        error: blocked ? 'Your account is blocked. Please try again later.' : errorMsg,
        isBlocked: blocked,
        blockedUntil: res?.blocked_until || null,
        remainingSeconds: typeof res?.remaining_seconds === 'number' ? res.remaining_seconds : null,
        remainingAttempts: blocked ? null : remaining,
      })
    } finally {
      submittingRef.current = false
      dispatch({ type: 'SUBMIT_END' })
    }
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    await submitLogin({ useFallback: false })
  }

  const handleRetryTyping = () => {
    dispatch({ type: 'RESET_CHALLENGE' })
    setPassword('')
    keystroke.reset()
    passwordInputRef.current?.focus()
  }

  const capturedKeys = keystroke.getFeatures().key_count

  return (
    <div className="auth-page">
      <div className="auth-card">
        <BlockedSignInAlert
          isBlocked={state.isBlocked}
          blockedUntil={state.blockedUntil}
          remainingSeconds={state.remainingSeconds}
        />

        <div className="auth-head">
          <div className="mb-16" style={{ marginBottom: 10 }}>
            <span className="badge badge-cyan">Biometric + Password Auth</span>
          </div>
          <h1 style={{ fontSize: 28 }}>Welcome back</h1>
          <p className="text-dim text-sm">Sign in to CrowdShield AI to manage campaigns, donations, and security alerts.</p>
        </div>

        <div className="glass-card card-pad">
          {!state.isBlocked && state.error && (
            <Alert type="danger">{state.error}</Alert>
          )}

          {state.challenge && (
            <Alert type="warning">
              <div>
                <strong>Additional check needed</strong>
                <div className="text-sm mt-8">{state.challenge.message}</div>
                {state.challenge.reasons.length > 0 && (
                  <ul className="text-sm mt-8" style={{ margin: '6px 0 0 18px', padding: 0 }}>
                    {state.challenge.reasons.map((r) => (
                      <li key={r}>{REASON_LABELS[r] || r}</li>
                    ))}
                  </ul>
                )}
                <div className="flex gap-8 mt-16" style={{ flexWrap: 'wrap' }}>
                  <button type="button" className="btn btn-outline btn-sm" disabled={state.busy} onClick={handleRetryTyping}>
                    Retry Typing Password
                  </button>
                  <button type="button" className="btn btn-primary btn-sm" disabled={state.busy} onClick={() => submitLogin({ useFallback: true })}>
                    Continue with Password Fallback
                  </button>
                </div>
              </div>
            </Alert>
          )}

          <form onSubmit={handleSubmit}>
            <div className="field">
              <label htmlFor="login-email">Email address</label>
              <input
                id="login-email"
                type="email" required value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="email"
              />
            </div>

            <PasswordField
              id="login-password"
              label="Password"
              value={password}
              onChange={handlePasswordChange}
              inputRef={passwordInputRef}
              keystrokeBind={keystroke.bind()}
              visible={state.showPassword}
              onToggleVisibility={() => dispatch({ type: 'TOGGLE_PASSWORD_VISIBILITY' })}
            />

            {!state.isBlocked && !state.error && state.remainingAttempts === null && (
              <div className="field-hint" style={{ marginBottom: 12 }}>
                {maxFailedAttempts} attempts remaining before 6-hour lockout.
              </div>
            )}

            <button type="submit" className="btn btn-primary btn-block" disabled={state.busy}>
              {state.busy && <span className="spinner" />}
              {state.stage === 'verifying' ? 'Verifying security proof…' : state.stage === 'signing-in' ? 'Signing in…' : 'Sign In'}
            </button>
          </form>

          <div className="security-note" style={{ flexDirection: 'column', gap: 8 }}>
            <div className="flex-between w-full" style={{ flexWrap: 'wrap', gap: 8 }}>
              <span className="text-sm" style={{ fontWeight: 600, color: 'var(--ink)' }}>
                🔒 Keystroke & PoW Protection
              </span>
              <span className={`badge ${capturedKeys > 0 ? 'badge-verified' : 'badge-neutral'}`}>
                {capturedKeys > 0 ? `${capturedKeys} timing samples` : 'Ready'}
              </span>
            </div>
            <span>Your typing rhythm (hold duration, inter-key timing, pauses, and corrections)
              supplements your password check. Raw keystrokes and passwords are never logged or stored,
              and password fallback remains available if your pattern is uncertain or unavailable.</span>
          </div>
        </div>

        <p className="auth-switch">
          Don't have an account? <Link to="/register" style={{ color: 'var(--forest)', fontWeight: 700 }}>Create one →</Link>
        </p>
      </div>
    </div>
  )
}
