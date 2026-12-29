import { useEffect, useState } from 'react'
import Alert from './Alert'
import { ConfirmModal } from './ui/ConfirmModal'
import type { Campaign } from '../types/api'

export interface ArchiveCampaignButtonProps {
  campaign: Campaign
  onArchive: (campaign: Campaign) => void
  disabled?: boolean
}

export function ArchiveCampaignButton({ campaign, onArchive, disabled = false }: ArchiveCampaignButtonProps) {
  return (
    <button
      type="button"
      className="btn btn-outline btn-sm"
      disabled={disabled}
      onClick={() => onArchive(campaign)}
      aria-label={`Archive campaign ${campaign.title}`}
      title="Archive campaign (removes from active listings while retaining history)"
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 6,
        borderColor: 'var(--amber)',
        color: 'var(--amber-ink)',
      }}
    >
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <polyline points="21 8 21 21 3 21 3 8" />
        <rect x="1" y="3" width="22" height="5" />
        <line x1="10" y1="12" x2="14" y2="12" />
      </svg>
      <span>Archive Campaign</span>
    </button>
  )
}

export interface AdminArchiveConfirmModalProps {
  campaign: Campaign | null
  busy: boolean
  onConfirm: () => void
  onCancel: () => void
}

export function AdminArchiveConfirmModal({ campaign, busy, onConfirm, onCancel }: AdminArchiveConfirmModalProps) {
  return (
    <ConfirmModal
      open={Boolean(campaign)}
      title="Archive Campaign?"
      message={
        campaign
          ? `Archive "${campaign.title}" (#${campaign.id})? Archived campaigns are removed from active listings and public browsing and stop accepting donations, while retaining donations, payment records, supporting documents, OCR findings, investigation history, and blockchain references.`
          : ''
      }
      confirmLabel="Archive Campaign"
      tone="violet"
      busy={busy}
      onConfirm={onConfirm}
      onCancel={onCancel}
    />
  )
}

export interface PermanentDeleteOrAnonymizeModalProps {
  campaign: Campaign | null
  mode: 'permanent-delete' | 'anonymize'
  busy: boolean
  blockedNotice?: string | null
  canFallbackAnonymize?: boolean
  onConfirmPermanentDelete: (confirmTitle: string) => void
  onConfirmAnonymize: (confirmTitle: string) => void
  onClose: () => void
}

export function PermanentDeleteOrAnonymizeModal({
  campaign,
  mode,
  busy,
  blockedNotice = null,
  canFallbackAnonymize = false,
  onConfirmPermanentDelete,
  onConfirmAnonymize,
  onClose,
}: PermanentDeleteOrAnonymizeModalProps) {
  const [typedTitle, setTypedTitle] = useState('')
  const [activeMode, setActiveMode] = useState<'permanent-delete' | 'anonymize'>(mode)

  useEffect(() => {
    setTypedTitle('')
    setActiveMode(mode)
  }, [campaign?.id, mode])

  useEffect(() => {
    if (canFallbackAnonymize) {
      setActiveMode('anonymize')
    }
  }, [canFallbackAnonymize])

  if (!campaign) return null

  const exactMatch = typedTitle === campaign.title
  const donations = Number(campaign.total_donation_count ?? campaign.donation_count ?? 0)
  const payments = Number(campaign.payment_count ?? 0)
  const refunds = Number(campaign.refund_count ?? 0)
  const disputes = Number(campaign.dispute_count ?? 0)
  const documents = Number(campaign.document_count ?? 0)
  const verifiedDocuments = Number(campaign.verified_document_count ?? 0)
  const blockchainRefs = Number(campaign.blockchain_count ?? 0)
  const hasProtected =
    Boolean(campaign.has_financial_history) ||
    donations > 0 ||
    payments > 0 ||
    refunds > 0 ||
    disputes > 0 ||
    verifiedDocuments > 0 ||
    blockchainRefs > 0 ||
    canFallbackAnonymize

  const effectiveMode = canFallbackAnonymize ? 'anonymize' : activeMode

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="perm-delete-modal-title"
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 1000,
        background: 'rgba(39, 51, 46, 0.45)',
        backdropFilter: 'blur(4px)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 16,
      }}
    >
      <div
        className="card"
        style={{
          width: '100%',
          maxWidth: 520,
          border: '1px solid var(--line-strong)',
          boxShadow: 'var(--shadow-md)',
          padding: 24,
        }}
      >
        <h3 id="perm-delete-modal-title" className="mb-8" style={{ fontSize: 18 }}>
          {effectiveMode === 'anonymize'
            ? 'Retention Protected — Anonymize Personal Data'
            : 'Permanently Delete Archived Campaign?'}
        </h3>

        {blockedNotice && (
          <div className="mb-12">
            <Alert type="warning">{blockedNotice}</Alert>
          </div>
        )}

        {effectiveMode === 'permanent-delete' ? (
          <div className="flex-col gap-12 mb-16">
            <Alert type="danger">
              <strong>Strong Warning:</strong> Permanent deletion permanently removes this archived campaign and cannot be undone.
            </Alert>
            {hasProtected && (
              <Alert type="warning">
                <strong>Retention Check:</strong> Backend records show existing history ({donations} donation(s), {payments} payment(s), {refunds} refund(s), {disputes} dispute(s), {documents} doc(s){verifiedDocuments > 0 ? ` (${verifiedDocuments} verified)` : ''}, {blockchainRefs} blockchain ref(s)). Attempting permanent deletion will be blocked by backend validation to protect financial/legal audit integrity.
              </Alert>
            )}
            <div className="text-sm text-dim" style={{ lineHeight: 1.55 }}>
              <div>
                <strong>Checked records on #{campaign.id}:</strong> {donations} donation(s), {payments} payment transaction(s), {refunds} refund(s), {disputes} dispute(s), {documents} supporting document(s), and {blockchainRefs} blockchain reference(s).
              </div>
              <div className="mt-8">
                <strong>Safe delete removes:</strong> archived campaign record (#{campaign.id}), narrative, transparency plan, unverified supporting files, and investigation drafts — while retaining system audit logs.
              </div>
            </div>
          </div>
        ) : (
          <div className="flex-col gap-12 mb-16">
            <Alert type="warning">
              <strong>Full deletion blocked:</strong> This archived campaign has protected records that must be retained for financial, legal, and blockchain integrity.
            </Alert>
            <div className="text-sm text-dim" style={{ lineHeight: 1.55 }}>
              <div>
                <strong>Protected records retained:</strong> {donations} donation(s), {payments} payment(s), {refunds} refund(s), {disputes} dispute(s), {documents} doc(s), and {blockchainRefs} blockchain reference(s), plus audit logs.
              </div>
              <div className="mt-8">
                <strong>Safe alternative (Anonymize Personal Data):</strong> removes the campaign title, personal story narrative, transparency breakdown, document issuer names, and visible creator attribution while preserving all required transaction, dispute, and blockchain records.
              </div>
            </div>
          </div>
        )}

        <div className="field mb-16">
          <label htmlFor="confirm-exact-campaign-title">
            Enter exact campaign title to confirm: <strong className="mono">{campaign.title}</strong>
          </label>
          <input
            id="confirm-exact-campaign-title"
            type="text"
            value={typedTitle}
            onChange={(e) => setTypedTitle(e.target.value)}
            placeholder={campaign.title}
            autoComplete="off"
          />
          {typedTitle.length > 0 && !exactMatch && (
            <div className="field-error">Title must match &quot;{campaign.title}&quot; character-for-character.</div>
          )}
        </div>

        <div className="flex gap-8" style={{ justifyContent: 'flex-end', flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-outline btn-sm" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          {effectiveMode === 'permanent-delete' ? (
            <button
              type="button"
              className="btn btn-danger btn-sm"
              disabled={busy || !exactMatch}
              onClick={() => onConfirmPermanentDelete(typedTitle)}
            >
              {busy ? 'Deleting…' : 'Delete Permanently'}
            </button>
          ) : (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={busy || !exactMatch || Boolean(campaign.anonymized_at)}
              onClick={() => onConfirmAnonymize(typedTitle)}
            >
              {busy ? 'Anonymizing…' : 'Anonymize Personal Data'}
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
