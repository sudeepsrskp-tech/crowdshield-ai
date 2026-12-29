import api from '../api'
import type {
  ApiErrorResponse,
  Campaign,
  CampaignDetailResponse,
  CampaignListParams,
  CreateCampaignPayload,
  DeleteCampaignResponse,
  User,
} from '../types/api'

interface AxiosLikeError {
  response?: { data?: ApiErrorResponse }
  message?: string
}

export function extractApiError(err: unknown, fallback = 'Request failed. Please try again.'): string {
  if (!err || typeof err !== 'object') return fallback
  const e = err as AxiosLikeError
  return e.response?.data?.error || e.response?.data?.message || e.message || fallback
}

export async function listCampaigns(params: CampaignListParams = {}): Promise<Campaign[]> {
  const qs = new URLSearchParams()
  if (params.q && params.q.trim()) qs.set('q', params.q.trim())
  if (params.filter && params.filter !== 'all') qs.set('filter', params.filter)
  if (params.sort && params.sort !== 'newest') qs.set('sort', params.sort)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  const { data } = await api.get<Campaign[]>(`/api/campaigns${suffix}`)
  return data
}

export async function getCampaignDetail(campaignId: number | string): Promise<CampaignDetailResponse> {
  const { data } = await api.get<CampaignDetailResponse>(`/api/campaigns/${campaignId}`)
  return data
}

export async function createCampaign(payload: CreateCampaignPayload): Promise<{
  message: string
  campaign_id: number
  currency: string
  risk_flagged: boolean
  transparency_plan?: import('../types/api').TransparencyPlan | null
}> {
  const { data } = await api.post('/api/campaigns', payload)
  return data
}

export function campaignHasFinancialHistory(campaign: Partial<Campaign> | null | undefined): boolean {
  if (!campaign) return false
  if (typeof campaign.has_financial_history === 'boolean') return campaign.has_financial_history
  return (
    Number(campaign.total_donation_count ?? campaign.donation_count ?? 0) > 0 ||
    Number(campaign.payment_count ?? 0) > 0 ||
    Number(campaign.blockchain_count ?? 0) > 0
  )
}

export function canManageCampaign(campaign: Partial<Campaign> | null | undefined, user: Partial<User> | null | undefined): boolean {
  if (!campaign || !user) return false
  if (Boolean(user.is_admin)) return true
  if (user.id == null || campaign.creator_id == null) return false
  return Number(user.id) === Number(campaign.creator_id)
}

export async function deleteCampaign(
  campaignId: number | string,
  mode: 'delete' | 'archive' = 'delete',
): Promise<DeleteCampaignResponse> {
  const suffix = mode === 'archive' ? '?mode=archive' : ''
  const { data } = await api.delete<DeleteCampaignResponse>(`/api/campaigns/${campaignId}${suffix}`)
  return data
}

export async function listAdminArchivedCampaigns(): Promise<Campaign[]> {
  const { data } = await api.get<Campaign[]>('/api/admin/campaigns/archived')
  return data
}

export async function archiveAdminCampaign(campaignId: number | string): Promise<DeleteCampaignResponse> {
  const { data } = await api.post<DeleteCampaignResponse>(`/api/admin/campaigns/${campaignId}/archive`)
  return data
}

export async function permanentDeleteArchivedCampaign(
  campaignId: number | string,
  confirmTitle: string,
): Promise<DeleteCampaignResponse> {
  const { data } = await api.delete<DeleteCampaignResponse>(
    `/api/admin/campaigns/${campaignId}/permanent-delete`,
    { data: { confirm_title: confirmTitle } },
  )
  return data
}

export async function anonymizeArchivedCampaign(
  campaignId: number | string,
  confirmTitle: string,
): Promise<DeleteCampaignResponse> {
  const { data } = await api.post<DeleteCampaignResponse>(
    `/api/admin/campaigns/${campaignId}/anonymize`,
    { confirm_title: confirmTitle },
  )
  return data
}
