import type { MouseEvent } from 'react'
import { ConfirmModal } from './ui/ConfirmModal'
import { campaignHasFinancialHistory, canManageCampaign } from '../services/campaignService'
import type { Campaign, User } from '../types/api'

export function TrashIcon() {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      style={{ flexShrink: 0 }}
    >
      <path d="M3 6h18" />
      <path d="M8 6V4h8v2" />
      <path d="M19 6l-1 14H6L5 6" />
      <path d="M10 11v6" />
      <path d="M14 11v6" />
    </svg>
  )
}

export interface CampaignDeleteButtonProps {
  campaign: Partial<Campaign>
  user?: Partial<User> | null
  forceAuthorized?: boolean
  disabled?: boolean
  onTrigger: (campaign: Campaign, mode: 'delete' | 'archive') => void
}

export function CampaignDeleteButton({
  campaign,
  user,
  forceAuthorized = false,
  disabled = false,
  onTrigger,
}: CampaignDeleteButtonProps) {
  const authorized = forceAuthorized || canManageCampaign(campaign, user)
  if (!authorized) return null

  const hasHistory = campaignHasFinancialHistory(campaign)
  const isActive = campaign.is_active === undefined ? true : Boolean(campaign.is_active)

  if (hasHistory && !isActive) {
    return <span className="badge badge-neutral">Archived</span>
  }

  const mode: 'delete' | 'archive' = hasHistory ? 'archive' : 'delete'
  const label = mode === 'archive' ? 'Archive' : 'Delete'

  const handleClick = (e: MouseEvent<HTMLButtonElement>) => {
    e.preventDefault()
    e.stopPropagation()
    onTrigger(campaign as Campaign, mode)
  }

  return (
    <button
      type="button"
      className="btn btn-danger btn-sm"
      disabled={disabled}
      aria-label={`${label} campaign ${campaign.title || ''}`.trim()}
      onClick={handleClick}
    >
      <TrashIcon />
      <span>{label}</span>
    </button>
  )
}

export interface CampaignDeleteModalProps {
  target: Partial<Campaign> | null
  mode: 'delete' | 'archive'
  busy: boolean
  onConfirm: () => void | Promise<void>
  onCancel: () => void
}

export function CampaignDeleteModal({
  target,
  mode,
  busy,
  onConfirm,
  onCancel,
}: CampaignDeleteModalProps) {
  const isArchive = mode === 'archive'
  const title = isArchive ? 'Archive Campaign?' : 'Delete Campaign?'
  const campaignName = target?.title ? `"${target.title}"` : 'this campaign'
  const message = isArchive
    ? `${campaignName} has existing donation, payment, or blockchain transaction history and cannot be permanently deleted. Archiving deactivates it and hides it from donors while preserving all financial and blockchain records.`
    : `Are you sure you want to permanently delete ${campaignName}? This action may be irreversible.`

  return (
    <ConfirmModal
      open={Boolean(target)}
      title={title}
      message={message}
      confirmLabel={isArchive ? 'Archive Campaign' : 'Delete Campaign'}
      cancelLabel="Cancel"
      tone="danger"
      busy={busy}
      onConfirm={onConfirm}
      onCancel={onCancel}
    />
  )
}
