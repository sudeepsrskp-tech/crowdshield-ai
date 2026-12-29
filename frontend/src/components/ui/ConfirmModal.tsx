import { useEffect } from 'react'

export interface ConfirmModalProps {
  open: boolean
  title: string
  message: string
  confirmLabel?: string
  cancelLabel?: string
  tone?: 'violet' | 'danger' | 'verified'
  busy?: boolean
  onConfirm: () => void | Promise<void>
  onCancel: () => void
}

/**
 * Accessible confirmation modal for high-impact actions such as deleting a campaign,
 * issuing a refund, rejecting an application, or finalizing a human review decision.
 */
export function ConfirmModal({
  open,
  title,
  message,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  tone = 'violet',
  busy = false,
  onConfirm,
  onCancel,
}: ConfirmModalProps) {
  useEffect(() => {
    if (!open || typeof document === 'undefined' || typeof document.addEventListener !== 'function') return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !busy) {
        onCancel()
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [open, busy, onCancel])

  if (!open) return null

  const confirmCls =
    tone === 'danger' ? 'btn-danger' : tone === 'verified' ? 'btn-verified' : 'btn-primary'

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-modal-title"
      aria-describedby="confirm-modal-desc"
      onClick={(e) => {
        if (e.target === e.currentTarget && !busy) onCancel()
      }}
    >
      <div className="glass-card card-pad" style={{ width: '100%', maxWidth: 440, background: 'var(--surface)' }}>
        <h3 id="confirm-modal-title" style={{ margin: '0 0 8px', fontSize: 18 }}>
          {title}
        </h3>
        <p id="confirm-modal-desc" className="text-sm text-dim" style={{ margin: '0 0 22px', lineHeight: 1.6 }}>
          {message}
        </p>

        <div className="flex gap-12" style={{ justifyContent: 'flex-end', flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-outline btn-sm" disabled={busy} onClick={onCancel}>
            {cancelLabel}
          </button>
          <button type="button" className={`btn ${confirmCls} btn-sm`} disabled={busy} onClick={onConfirm}>
            {busy && <span className="spinner" aria-hidden="true" />}
            {busy ? 'Processing…' : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  )
}
