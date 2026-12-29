import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'

export type ToastTone = 'success' | 'info' | 'warning' | 'danger'

export interface ToastInput {
  type?: ToastTone
  title: string
  message?: string
  durationMs?: number
}

interface ToastRecord extends ToastInput {
  id: string
  type: ToastTone
}

interface ToastContextValue {
  showToast: (toast: ToastInput) => string
  dismissToast: (id: string) => void
}

const NOOP_TOAST: ToastContextValue = {
  showToast: () => '',
  dismissToast: () => {},
}

const ToastContext = createContext<ToastContextValue>(NOOP_TOAST)

const TONE_BADGE: Record<ToastTone, { icon: string; badgeCls: string }> = {
  success: { icon: '✓', badgeCls: 'badge-verified' },
  info: { icon: 'ℹ', badgeCls: 'badge-cyan' },
  warning: { icon: '⚠', badgeCls: 'badge-pending' },
  danger: { icon: '⛔', badgeCls: 'badge-danger' },
}

/**
 * Provides global non-blocking toast notifications with safe auto-dismiss timers.
 */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastRecord[]>([])
  const timersRef = useRef<Map<string, ReturnType<typeof setTimeout>>>(new Map())

  const dismissToast = useCallback((id: string) => {
    const existing = timersRef.current.get(id)
    if (existing) {
      clearTimeout(existing)
      timersRef.current.delete(id)
    }
    setToasts((prev) => prev.filter((item) => item.id !== id))
  }, [])

  const showToast = useCallback(
    (input: ToastInput) => {
      const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
      const duration = input.durationMs ?? 4500
      const entry: ToastRecord = {
        id,
        type: input.type || 'info',
        title: input.title,
        message: input.message,
        durationMs: duration,
      }
      setToasts((prev) => [...prev.slice(-3), entry])
      if (duration > 0) {
        const timer = setTimeout(() => dismissToast(id), duration)
        timersRef.current.set(id, timer)
      }
      return id
    },
    [dismissToast],
  )

  useEffect(() => {
    const activeTimers = timersRef.current
    return () => {
      activeTimers.forEach((timer) => clearTimeout(timer))
      activeTimers.clear()
    }
  }, [])

  const value = useMemo(() => ({ showToast, dismissToast }), [showToast, dismissToast])

  return (
    <ToastContext.Provider value={value}>
      {children}
      {toasts.length > 0 && (
        <div className="toast-viewport" aria-live="polite" aria-label="Notifications">
          {toasts.map((toast) => {
            const meta = TONE_BADGE[toast.type]
            const role = toast.type === 'danger' || toast.type === 'warning' ? 'alert' : 'status'
            return (
              <div key={toast.id} className="toast-item" role={role}>
                <span className={`badge ${meta.badgeCls}`} aria-hidden="true" style={{ padding: '4px 8px' }}>
                  {meta.icon}
                </span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontWeight: 700, fontSize: 13.5, color: 'var(--ink)' }}>{toast.title}</div>
                  {toast.message && (
                    <div className="text-sm text-dim" style={{ marginTop: 3 }}>{toast.message}</div>
                  )}
                </div>
                <button
                  type="button"
                  className="btn-ghost btn-sm"
                  aria-label="Dismiss notification"
                  onClick={() => dismissToast(toast.id)}
                  style={{ padding: '2px 6px' }}
                >
                  ✕
                </button>
              </div>
            )
          })}
        </div>
      )}
    </ToastContext.Provider>
  )
}

export function useToast(): ToastContextValue {
  return useContext(ToastContext)
}
