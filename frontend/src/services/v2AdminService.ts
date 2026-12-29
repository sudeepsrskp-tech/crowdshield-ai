import v2Api, { clearV2Token, getV2Token, notifyV2Unauthorized, setV2Token } from './v2Api'
import { EMPTY_FEATURES, solvePow } from '../hooks/useKeystroke'
import type {
  BlockchainHealthResponse,
  BlockchainRecordListResponse,
  BlockchainStatusResponse,
  BlockchainVerifyResponse,
  CampaignBriefingResponse,
  CampaignGraphRiskResponse,
  DocumentFindingRead,
  DocumentListResponse,
  DocumentUploadResponse,
  InvestigationClearResponse,
  InvestigationListResponse,
  InvestigationRead,
  LLMStatusResponse,
  MlStatusResponse,
  RagIndexResponse,
  RagQueryResponse,
  RagSearchResponse,
  V2LoginResponse,
  V2UserPublic,
} from '../types/v2'

interface AxiosLikeError {
  response?: { status?: number; data?: { error?: string; code?: string; message?: string } }
  message?: string
}

export function extractV2Error(err: unknown, fallback = 'FastAPI v2 request failed.'): string {
  if (!err || typeof err !== 'object') return fallback
  const e = err as AxiosLikeError
  return e.response?.data?.error || e.response?.data?.message || e.message || fallback
}

export function isV2UnauthorizedError(err: unknown): boolean {
  if (!err || typeof err !== 'object') return false
  return (err as AxiosLikeError).response?.status === 401
}

export function expireV2Session(message: string): void {
  notifyV2Unauthorized(message)
}

export function hasV2Session(): boolean {
  return Boolean(getV2Token())
}

export function disconnectV2Session(): void {
  clearV2Token()
}

export async function loginV2Admin(
  email: string,
  password: string,
): Promise<V2UserPublic> {
  let difficulty = 4
  try {
    const cfg = await v2Api.get<{ pow_difficulty?: number }>('/api/v2/auth/config')
    if (typeof cfg.data?.pow_difficulty === 'number') {
      difficulty = cfg.data.pow_difficulty
    }
  } catch {
    // Fallback cleanly to default difficulty 4
  }

  const normalizedEmail = email.trim().toLowerCase()
  const nonce = await solvePow(EMPTY_FEATURES, normalizedEmail, difficulty)
  const firstRes = await v2Api.post<V2LoginResponse & { fallback_required?: boolean; fallback_token?: string }>(
    '/api/v2/auth/login',
    {
      email: normalizedEmail,
      password,
      pow_nonce: nonce,
      keystroke: EMPTY_FEATURES,
      use_fallback: true,
    },
  )

  let finalData = firstRes.data
  if (firstRes.status === 202 && firstRes.data?.fallback_required && firstRes.data?.fallback_token) {
    const retryNonce = await solvePow(EMPTY_FEATURES, normalizedEmail, difficulty)
    const secondRes = await v2Api.post<V2LoginResponse>('/api/v2/auth/login', {
      email: normalizedEmail,
      password,
      pow_nonce: retryNonce,
      keystroke: EMPTY_FEATURES,
      use_fallback: true,
      fallback_token: firstRes.data.fallback_token,
    })
    finalData = secondRes.data
  }

  if (!finalData?.access_token) {
    throw new Error('Authentication did not return an access token.')
  }
  if (!finalData.user?.is_admin) {
    throw new Error('Administrator privileges are required to access the AI Investigation Workspace.')
  }
  setV2Token(finalData.access_token)
  return finalData.user
}

export async function getV2Me(): Promise<V2UserPublic> {
  const { data } = await v2Api.get<{ user: V2UserPublic }>('/api/v2/auth/me')
  return data.user
}

export async function getMlStatus(): Promise<MlStatusResponse> {
  const { data } = await v2Api.get<MlStatusResponse>('/api/v2/admin/ml/status')
  return data
}

export async function getLlmStatus(): Promise<LLMStatusResponse> {
  const { data } = await v2Api.get<LLMStatusResponse>('/api/v2/admin/llm/status')
  return data
}

export async function getCampaignGraphRisk(campaignId: number): Promise<CampaignGraphRiskResponse> {
  const { data } = await v2Api.get<CampaignGraphRiskResponse>(`/api/v2/admin/campaigns/${campaignId}/graph-risk`)
  return data
}

export async function listCampaignDocuments(campaignId: number): Promise<DocumentListResponse> {
  const { data } = await v2Api.get<DocumentListResponse>(`/api/v2/campaigns/${campaignId}/documents`)
  return data
}

export async function uploadCampaignDocument(campaignId: number, file: File): Promise<DocumentUploadResponse> {
  const formData = new FormData()
  formData.append('file', file)
  const { data } = await v2Api.post<DocumentUploadResponse>(
    `/api/v2/campaigns/${campaignId}/documents`,
    formData,
    { headers: { 'Content-Type': 'multipart/form-data' } },
  )
  return data
}

export async function generateCampaignBriefing(
  campaignId: number,
  question: string,
): Promise<CampaignBriefingResponse> {
  const { data } = await v2Api.post<CampaignBriefingResponse>('/api/v2/admin/llm/briefing', {
    campaign_id: campaignId,
    question,
  })
  return data
}

export async function processDocumentOcr(documentId: number): Promise<DocumentFindingRead> {
  const { data } = await v2Api.post<DocumentFindingRead>(`/api/v2/admin/documents/${documentId}/process`, {})
  return data
}

export async function reviewDocumentFinding(
  findingId: number,
  decision: 'confirmed_match' | 'confirmed_mismatch' | 'uncertain',
  notes = '',
): Promise<{ message: string; review_status: string }> {
  const { data } = await v2Api.post<{ message: string; review_status: string }>(
    `/api/v2/admin/document-findings/${findingId}/review`,
    { decision, notes },
  )
  return data
}

export async function indexCampaignRag(campaignId: number): Promise<RagIndexResponse> {
  const { data } = await v2Api.post<RagIndexResponse>('/api/v2/admin/rag/index', {
    campaign_id: campaignId,
    embedding_mode: 'local',
  })
  return data
}

export async function searchCampaignRag(campaignId: number, query: string): Promise<RagSearchResponse> {
  const { data } = await v2Api.post<RagSearchResponse>('/api/v2/admin/rag/search', {
    campaign_id: campaignId,
    query,
    top_k: 4,
    embedding_mode: 'local',
  })
  return data
}

export async function queryCampaignRag(campaignId: number, question: string): Promise<RagQueryResponse> {
  const { data } = await v2Api.post<RagQueryResponse>('/api/v2/admin/rag/query', {
    campaign_id: campaignId,
    question,
    top_k: 4,
    embedding_mode: 'local',
  })
  return data
}

export async function runInvestigation(
  campaignId: number,
  question: string,
  useLlmSynthesis = false,
): Promise<InvestigationRead> {
  const { data } = await v2Api.post<InvestigationRead>('/api/v2/admin/investigations/run', {
    campaign_id: campaignId,
    question,
    use_llm_synthesis: useLlmSynthesis,
  })
  return data
}

export async function listInvestigations(campaignId: number): Promise<InvestigationListResponse> {
  const { data } = await v2Api.get<InvestigationListResponse>(
    `/api/v2/admin/investigations?campaign_id=${campaignId}`,
  )
  return data
}

export async function decideInvestigation(
  investigationId: number,
  decision: 'approved' | 'rejected' | 'needs_info',
  decisionNotes: string,
): Promise<InvestigationRead> {
  const { data } = await v2Api.post<InvestigationRead>(
    `/api/v2/admin/investigations/${investigationId}/decision`,
    { decision, decision_notes: decisionNotes || null },
  )
  return data
}

export async function clearInvestigation(investigationId: number): Promise<InvestigationClearResponse> {
  const { data } = await v2Api.delete<InvestigationClearResponse>(
    `/api/v2/admin/investigations/${investigationId}`,
  )
  return data
}

export async function getBlockchainStatus(): Promise<BlockchainStatusResponse> {
  const { data } = await v2Api.get<BlockchainStatusResponse>('/api/v2/blockchain/status')
  return data
}

export async function getBlockchainHealth(): Promise<BlockchainHealthResponse> {
  const { data } = await v2Api.get<BlockchainHealthResponse>('/api/v2/blockchain/health')
  return data
}

export async function listAdminBlockchainRecords(campaignId: number): Promise<BlockchainRecordListResponse> {
  const { data } = await v2Api.get<BlockchainRecordListResponse>(
    `/api/v2/admin/blockchain/records?campaign_id=${campaignId}`,
  )
  return data
}

export async function verifyBlockchainRecord(recordId: number): Promise<BlockchainVerifyResponse> {
  const { data } = await v2Api.post<BlockchainVerifyResponse>('/api/v2/admin/blockchain/verify', {
    record_id: recordId,
  })
  return data
}

export async function verifyTransactionHash(
  txHash: string,
  expectedCampaignId?: number,
  expectedDonationId?: number,
): Promise<BlockchainVerifyResponse> {
  const { data } = await v2Api.post<BlockchainVerifyResponse>('/api/v2/admin/blockchain/verify', {
    tx_hash: txHash.trim(),
    expected_campaign_id: expectedCampaignId ?? null,
    expected_donation_id: expectedDonationId ?? null,
  })
  return data
}

export async function listV2AdminCampaigns(): Promise<{
  items: Array<{ id: number; title: string; status?: string }>
  count: number
}> {
  const { data } = await v2Api.get<{
    items: Array<{ id: number; title: string; status?: string }>
    count: number
  }>('/api/v2/admin/campaigns')
  return data
}
