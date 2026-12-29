import { useEffect } from 'react'
import { HashChip } from '../ui/HashChip'
import { formatDonationAmount } from '../../utils/currency'

export interface DonationReceiptItem {
  id: number
  campaign_id: number
  campaign_title: string
  amount: number
  amount_inr?: number
  original_amount?: number
  currency?: string
  payment_method?: string
  payment_status?: string
  review_status?: string
  is_suspicious?: boolean | number
  tx_hash?: string
  donated_at: string
}

export interface DonationReceiptModalProps {
  donation: DonationReceiptItem | null
  donorName?: string
  etherscanBase?: string
  onClose: () => void
}

/**
 * Displays a structured, printable INR donation receipt including verified status
 * and Ethereum Sepolia hash reference when available.
 */
export function DonationReceiptModal({
  donation,
  donorName = 'Supporter',
  etherscanBase = 'https://sepolia.etherscan.io/tx/',
  onClose,
}: DonationReceiptModalProps) {
  useEffect(() => {
    if (!donation || typeof document === 'undefined' || typeof document.addEventListener !== 'function') return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [donation, onClose])

  if (!donation) return null

  const formattedAmount = formatDonationAmount(donation, null)
  const methodLabel = String(donation.payment_method || 'legacy').toUpperCase()
  const paymentStatus = String(donation.payment_status || 'paid').toUpperCase()
  const reviewLabel =
    donation.review_status === 'cleared'
      ? 'Verified by Admin'
      : donation.is_suspicious
        ? 'Under Routine Review'
        : 'Normal Screening'

  const handlePrint = () => {
    if (typeof window !== 'undefined' && typeof window.print === 'function') {
      window.print()
    }
  }

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="receipt-modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div className="glass-card card-pad" style={{ width: '100%', maxWidth: 480, background: 'var(--surface)' }}>
        <div className="flex-between mb-16">
          <span className="badge badge-cyan">Donation Receipt</span>
          <span className="mono text-sm text-dim">REC-{String(donation.id).padStart(6, '0')}</span>
        </div>

        <h3 id="receipt-modal-title" style={{ margin: '0 0 6px', fontSize: 19 }}>
          {donation.campaign_title}
        </h3>
        <p className="text-sm text-dim" style={{ margin: '0 0 18px' }}>
          Issued for <strong>{donorName}</strong> on {new Date(donation.donated_at).toLocaleString()}
        </p>

        <div
          style={{
            background: 'var(--surface-2)',
            border: '1px solid var(--line)',
            borderRadius: 12,
            padding: 16,
            marginBottom: 18,
            display: 'flex',
            flexDirection: 'column',
            gap: 10,
          }}
        >
          <div className="flex-between">
            <span className="text-sm text-dim">Contribution Amount</span>
            <strong className="mono" style={{ fontSize: 18, color: 'var(--cyan-2)' }}>{formattedAmount}</strong>
          </div>
          <div className="flex-between">
            <span className="text-sm text-dim">Payment Method</span>
            <span className="text-sm mono">{methodLabel}</span>
          </div>
          <div className="flex-between">
            <span className="text-sm text-dim">Payment Status</span>
            <span className={`badge ${paymentStatus === 'PAID' ? 'badge-verified' : 'badge-neutral'}`}>
              {paymentStatus}
            </span>
          </div>
          <div className="flex-between">
            <span className="text-sm text-dim">Compliance Check</span>
            <span className="text-sm">{reviewLabel}</span>
          </div>
          <div className="flex-between" style={{ alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
            <span className="text-sm text-dim">Ledger Proof</span>
            <HashChip
              hash={donation.tx_hash || ''}
              href={donation.tx_hash ? `${etherscanBase}${donation.tx_hash}` : undefined}
            />
          </div>
        </div>

        <div className="flex gap-12" style={{ justifyContent: 'flex-end', flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-outline btn-sm" onClick={handlePrint}>
            Print Receipt
          </button>
          <button type="button" className="btn btn-primary btn-sm" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>
  )
}
