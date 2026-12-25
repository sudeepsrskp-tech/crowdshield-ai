import { useState } from 'react'

function EyeIcon({ visible }) {
  if (visible) {
    return (
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false" style={{ pointerEvents: 'none' }}>
        <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94" />
        <path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19" />
        <line x1="1" y1="1" x2="23" y2="23" />
      </svg>
    )
  }
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false" style={{ pointerEvents: 'none' }}>
      <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
      <circle cx="12" cy="12" r="3" />
    </svg>
  )
}

export default function PasswordField({
  id = 'password',
  label = 'Password',
  value,
  onChange,
  inputRef,
  autoComplete = 'current-password',
  required = true,
  keystrokeBind = {},
  visible,
  onToggleVisibility,
  defaultVisible = false,
}) {
  const [internalVisible, setInternalVisible] = useState(defaultVisible)
  const isControlled = typeof visible === 'boolean'
  const isVisible = isControlled ? visible : internalVisible

  const handleToggle = () => {
    if (onToggleVisibility) {
      onToggleVisibility(!isVisible)
    } else {
      setInternalVisible((prev) => !prev)
    }
  }

  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className="password-wrap">
        <input
          ref={inputRef}
          id={id}
          type={isVisible ? 'text' : 'password'}
          required={required}
          value={value}
          onChange={onChange}
          autoComplete={autoComplete}
          {...keystrokeBind}
        />
        <button
          type="button"
          className="password-toggle"
          onClick={handleToggle}
          aria-label={isVisible ? 'Hide password' : 'Show password'}
          aria-pressed={isVisible}
          aria-controls={id}
          title={isVisible ? 'Hide password' : 'Show password'}
        >
          <EyeIcon visible={isVisible} />
        </button>
      </div>
    </div>
  )
}
