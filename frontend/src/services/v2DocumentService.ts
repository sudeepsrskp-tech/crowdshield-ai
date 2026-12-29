import { EMPTY_FEATURES, solvePow } from '../hooks/useKeystroke'
import { extractV2Error } from './v2AdminService'
import v2Api, { getV2Token, setV2Token } from './v2Api'
import type {
  DocumentListResponse,
  DocumentUploadResponse,
  V2LoginResponse,
  V2UserPublic,
} from '../types/v2'

export const MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
export const ALLOWED_DOCUMENT_EXTENSIONS = ['.pdf', '.png', '.jpg', '.jpeg']
export const ALLOWED_DOCUMENT_MIMES = new Set(['application/pdf', 'image/png', 'image/jpeg', 'image/jpg'])

export interface V2HealthStatus {
  available: boolean
  detail: string
}

export function validateDocumentFileClient(file: File | null | undefined): string {
  if (!file) return 'Choose a PDF, PNG, or JPEG supporting document first.'
  if (file.size <= 0) return 'Selected file is empty.'
  if (file.size > MAX_DOCUMENT_BYTES) {
    return `File "${file.name}" exceeds the 5 MB upload limit.`
  }
  const lower = String(file.name || '').toLowerCase()
  const validExt = ALLOWED_DOCUMENT_EXTENSIONS.some((ext) => lower.endsWith(ext))
  if (!validExt) {
    return 'Unsupported file type. Only PDF, PNG, and JPEG invoices or quotations are allowed.'
  }
  const mime = String(file.type || '').toLowerCase()
  if (mime && mime !== 'application/octet-stream' && !ALLOWED_DOCUMENT_MIMES.has(mime)) {
    return `Unsupported content type "${file.type}". Upload a PDF, PNG, or JPEG file.`
  }
  return ''
}

export async function checkV2DocumentServiceHealth(): Promise<V2HealthStatus> {
  try {
    const res = await v2Api.get<{ status?: string }>('/api/v2/health', { timeout: 3000 })
    if (res.status >= 200 && res.status < 300) {
      return { available: true, detail: 'FastAPI v2 document service connected.' }
    }
    return { available: false, detail: `FastAPI v2 returned unexpected status ${res.status}.` }
  } catch (err) {
    const detail = extractV2Error(err, 'FastAPI v2 document service is not running or unreachable right now.')
    return { available: false, detail }
  }
}

export async function loginV2Account(email: string, password: string): Promise<V2UserPublic> {
  let difficulty = 4
  try {
    const cfg = await v2Api.get<{ pow_difficulty?: number }>('/api/v2/auth/config')
    if (typeof cfg.data?.pow_difficulty === 'number') {
      difficulty = cfg.data.pow_difficulty
    }
  } catch {
    // Use default difficulty 4 cleanly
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
    throw new Error('FastAPI v2 did not return an access token.')
  }
  setV2Token(finalData.access_token)
  return finalData.user
}

export function hasV2AuthToken(): boolean {
  return Boolean(getV2Token())
}

export async function uploadSupportingDocument(
  campaignId: number | string,
  file: File,
): Promise<DocumentUploadResponse> {
  const formData = new FormData()
  formData.append('file', file)
  const { data } = await v2Api.post<DocumentUploadResponse>(
    `/api/v2/campaigns/${campaignId}/documents`,
    formData,
    { headers: { 'Content-Type': 'multipart/form-data' } },
  )
  return data
}

export async function fetchCampaignSupportingDocuments(
  campaignId: number | string,
): Promise<DocumentListResponse> {
  const { data } = await v2Api.get<DocumentListResponse>(`/api/v2/campaigns/${campaignId}/documents`)
  return data
}
