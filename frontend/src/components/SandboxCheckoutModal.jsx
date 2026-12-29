import { useState } from 'react'
import { formatInr } from '../utils/currency'

const METHOD_NAMES = {
  upi: 'UPI (GPay / PhonePe / Paytm / BHIM)',
  card: 'Credit / Debit Card (Demo)',
  netbanking: 'Netbanking (Demo Bank)',
  wallet: 'Digital Wallet (Demo)',
}

export default function SandboxCheckoutModal({ order, onOutcome, onCancel }) {
  const [busyAction, setBusyAction] = useState('')

  if (!order) return null

  const runAction = async (label, fn) => {
    setBusyAction(label)
    try {
      await fn()
    } finally {
      setBusyAction('')
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="sandbox-checkout-title"
      style={{
        position: 'fixed',
        inset: 0,
        background: 'rgba(39, 51, 46, 0.45)',
        backdropFilter: 'blur(4px)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 16,
        zIndex: 60,
      }}
    >
      <div className="glass-card card-pad" style={{ width: '100%', maxWidth: 440, background: 'var(--surface)' }}>
        <div className="flex-between mb-16">
          <span className="badge badge-pending">Demo Sandbox · ₹0 Real Money</span>
          <span className="text-sm text-dim mono">{order.order_id}</span>
        </div>

        <h3 id="sandbox-checkout-title" style={{ marginTop: 0, marginBottom: 6 }}>
          Simulated INR Payment Checkout
        </h3>
        <p className="text-sm text-dim" style={{ marginTop: 0 }}>
          Supporting <strong>{order.campaign_title}</strong>
        </p>

        <div
          style={{
            background: 'var(--surface-2)',
            borderRadius: 10,
            padding: '12px 14px',
            marginBottom: 16,
            border: '1px solid var(--line)',
          }}
        >
          <div className="flex-between">
            <span className="text-sm text-dim">Amount</span>
            <strong className="mono" style={{ fontSize: 18 }}>{formatInr(order.amount, 2)}</strong>
          </div>
          <div className="flex-between mt-8">
            <span className="text-sm text-dim">Selected Method</span>
            <span className="text-sm" style={{ fontWeight: 600 }}>
              {METHOD_NAMES[order.payment_method] || String(order.payment_method || 'upi').toUpperCase()}
            </span>
          </div>
        </div>

        <div className="alert alert-info text-sm">
          No real bank account, real UPI PIN, card number, or CVV is charged or collected in Demo Sandbox mode. Choose an outcome below to test the verified payment flow:
        </div>

        <div className="flex-col gap-8">
          <button
            type="button"
            className="btn btn-verified btn-block"
            disabled={Boolean(busyAction)}
            onClick={() => runAction('captured', () => onOutcome('captured'))}
          >
            {busyAction === 'captured' ? 'Verifying Signature…' : 'Simulate Payment Success'}
          </button>
          <button
            type="button"
            className="btn btn-outline btn-block"
            disabled={Boolean(busyAction)}
            onClick={() => runAction('pending', () => onOutcome('pending'))}
          >
            {busyAction === 'pending' ? 'Simulating…' : 'Simulate Pending Confirmation'}
          </button>
          <button
            type="button"
            className="btn btn-danger btn-block"
            disabled={Boolean(busyAction)}
            onClick={() => runAction('failed', () => onOutcome('failed'))}
          >
            {busyAction === 'failed' ? 'Simulating…' : 'Simulate Payment Failure'}
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-block"
            disabled={Boolean(busyAction)}
            onClick={() => runAction('cancel', () => onCancel())}
          >
            Cancel Payment
          </button>
        </div>
      </div>
    </div>
  )
}
