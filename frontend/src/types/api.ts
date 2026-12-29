// Domain & API contract interfaces mirroring Flask (and upcoming FastAPI) JSON schemas.

export type CurrencyCode = 'INR' | 'USD'
export type CampaignStatus = 'pending' | 'approved' | 'rejected'
export type CampaignFilterMode = 'all' | 'active' | 'funded'
export type CampaignSortMode = 'newest' | 'funded' | 'goal'

export type PaymentMethodId = 'upi' | 'card' | 'netbanking' | 'wallet' | 'legacy'
export type PaymentStatus = 'pending' | 'paid' | 'failed' | 'cancelled' | 'refunded'
export type RiskLevel = 'Low' | 'Medium' | 'High'

export interface User {
  id: number
  username: string
  email: string
  is_admin: boolean
  profile_complete: boolean
  full_name?: string | null
  phone?: string | null
  street_address?: string | null
  city?: string | null
  country?: string | null
  bio?: string | null
}

export interface AllocationItem {
  id: string
  expense_name: string
  amount: number
}

export interface MilestoneItem {
  id: string
  title: string
  target_date: string
  description: string
}

export interface TransparencyPlan {
  allocations: AllocationItem[]
  milestones: MilestoneItem[]
  total_allocated_inr?: number
  remaining_inr?: number
  exceeds_goal?: boolean
}

export interface Campaign {
  id: number
  title: string
  description: string
  goal_amount: number
  current_amount: number
  currency: CurrencyCode
  goal_amount_inr?: number
  current_amount_inr?: number
  display_currency?: 'INR'
  exchange_rate?: number
  progress: number
  is_funded: boolean
  creator_id: number
  creator_name: string
  status: CampaignStatus
  is_active: boolean | number
  is_archived?: boolean
  archived_at?: string | null
  anonymized_at?: string | null
  is_anonymized?: boolean
  risk_flagged?: boolean | number
  donation_count?: number
  total_donation_count?: number
  payment_count?: number
  refund_count?: number
  dispute_count?: number
  document_count?: number
  verified_document_count?: number
  blockchain_count?: number
  has_financial_history?: boolean | number
  can_delete?: boolean
  can_archive?: boolean
  can_permanent_delete?: boolean
  can_anonymize?: boolean
  transparency_plan?: TransparencyPlan | null
  created_at: string
  updated_at?: string | null
}

export interface DeleteCampaignResponse {
  message: string
  action?: 'deleted' | 'archived' | 'anonymized'
  campaign_id?: number
  is_active?: boolean
  archived_at?: string | null
  anonymized_at?: string | null
  can_archive?: boolean
  can_anonymize?: boolean
  preserved_donations?: number
  preserved_payments?: number
  preserved_refunds?: number
  preserved_disputes?: number
  preserved_documents?: number
  preserved_verified_documents?: number
  preserved_blockchain_records?: number
  deleted_records?: Record<string, number>
  retained_records?: string[]
  retained_scope?: string[]
}

export interface CampaignListParams {
  q?: string
  filter?: CampaignFilterMode
  sort?: CampaignSortMode
}

export interface CreateCampaignPayload {
  title: string
  description: string
  goal_amount: number | string
  transparency_plan?: {
    allocations: Array<{ id?: string; expense_name: string; amount: number }>
    milestones: Array<{ id?: string; title: string; target_date: string; description?: string }>
  } | null
}

export interface DonationRecord {
  id: number
  amount: number
  currency: CurrencyCode
  amount_inr?: number
  payment_method?: PaymentMethodId
  payment_status?: PaymentStatus
  donor_name?: string
  campaign_id?: number
  campaign_title?: string
  is_suspicious: boolean | number
  anomaly_score?: number | null
  risk_level?: RiskLevel
  reason_codes?: string[]
  review_status?: string
  tx_hash?: string
  donated_at: string
}

export interface CampaignDetailResponse {
  campaign: Campaign
  donations: DonationRecord[]
  etherscan_base: string
}

export interface ApiErrorResponse {
  error?: string
  code?: string
  message?: string
  can_archive?: boolean
  donation_count?: number
  payment_count?: number
  blockchain_count?: number
}
