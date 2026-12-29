import { useCallback, useEffect, useState, type FormEvent } from 'react'
import Alert from '../Alert'
import PasswordField from '../PasswordField'
import { extractV2Error, indexCampaignRag, processDocumentOcr } from '../../services/v2AdminService'
import {
  checkV2DocumentServiceHealth,
  fetchCampaignSupportingDocuments,
  hasV2AuthToken,
  loginV2Account,
  uploadSupportingDocument,
  validateDocumentFileClient,
  type V2HealthStatus,
} from '../../services/v2DocumentService'
import { formatInr } from '../../utils/currency'
import type { DocumentSummary } from '../../types/v2'

const OCR_BADGE_CLASS: Record<string, string> = {
  pending: 'badge-pending',
  processing: 'badge-cyan',
  completed: 'badge-verified',
  failed: 'badge-danger',
}

export interface CampaignDocumentUploaderProps {
  campaignId: number | string
  campaignTitle?: string
  defaultEmail?: string
  isAdmin?: boolean
}

export default function CampaignDocumentUploader({
  campaignId,
  campaignTitle = '',
  defaultEmail = '',
  isAdmin = false,
}: CampaignDocumentUploaderProps) {
  const [health, setHealth] = useState<V2HealthStatus | null>(null)
  const [checkingHealth, setCheckingHealth] = useState(true)
  const [v2Connected, setV2Connected] = useState<boolean>(() => hasV2AuthToken())

  const [loginEmail, setLoginEmail] = useState(defaultEmail)
  const [loginPassword, setLoginPassword] = useState('')
  const [authBusy, setAuthBusy] = useState(false)
  const [authError, setAuthError] = useState('')

  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [fileError, setFileError] = useState('')
  const [uploadBusy, setUploadBusy] = useState(false)
  const [uploadMessage, setUploadMessage] = useState('')
  const [uploadError, setUploadError] = useState('')

  const [docs, setDocs] = useState<DocumentSummary[]>([])
  const [loadingDocs, setLoadingDocs] = useState(false)
  const [docsError, setDocsError] = useState('')
  const [processingId, setProcessingId] = useState<number | null>(null)

  const refreshDocuments = useCallback(async () => {
    if (!hasV2AuthToken()) return
    setLoadingDocs(true)
    setDocsError('')
    try {
      const res = await fetchCampaignSupportingDocuments(campaignId)
      setDocs(res.items || [])
    } catch (err: unknown) {
      const status = (err as { response?: { status?: number } })?.response?.status
      if (status === 401) {
        setV2Connected(false)
      }
      setDocsError(
        status === 404
          ? `Campaign #${campaignId} was saved in Flask, but is not present in the FastAPI v2 database yet.`
          : extractV2Error(err, 'Could not fetch document processing status from FastAPI v2.'),
      )
    } finally {
      setLoadingDocs(false)
    }
  }, [campaignId])

  const probeHealth = useCallback(async () => {
    setCheckingHealth(true)
    const status = await checkV2DocumentServiceHealth()
    setHealth(status)
    setCheckingHealth(false)
    if (status.available && hasV2AuthToken()) {
      setV2Connected(true)
      void refreshDocuments()
    }
  }, [refreshDocuments])

  useEffect(() => {
    void probeHealth()
  }, [probeHealth])

  const handleV2SignIn = async (e: FormEvent) => {
    e.preventDefault()
    setAuthError('')
    setAuthBusy(true)
    try {
      await loginV2Account(loginEmail, loginPassword)
      setLoginPassword('')
      setV2Connected(true)
      await refreshDocuments()
    } catch (err) {
      setAuthError(extractV2Error(err, 'FastAPI v2 authentication failed.'))
    } finally {
      setAuthBusy(false)
    }
  }

  const handleUpload = async (e: FormEvent) => {
    e.preventDefault()
    const validationErr = validateDocumentFileClient(selectedFile)
    if (validationErr || !selectedFile) {
      setFileError(validationErr || 'Choose a valid PDF, PNG, or JPEG file.')
      return
    }
    setFileError('')
    setUploadError('')
    setUploadMessage('')
    setUploadBusy(true)
    try {
      const res = await uploadSupportingDocument(campaignId, selectedFile)
      setUploadMessage(
        `${res.original_filename} uploaded securely (OCR status: ${res.ocr_status}, queue: ${res.queue_status}).`,
      )
      setSelectedFile(null)
      await refreshDocuments()
    } catch (err: unknown) {
      const status = (err as { response?: { status?: number } })?.response?.status
      if (status === 401) {
        setV2Connected(false)
      }
      setUploadError(extractV2Error(err, 'Document upload failed on FastAPI v2.'))
    } finally {
      setUploadBusy(false)
    }
  }

  const handleAdminOcrAndRag = async (docId: number) => {
    setProcessingId(docId)
    setDocsError('')
    try {
      await processDocumentOcr(docId)
      await indexCampaignRag(Number(campaignId))
      await refreshDocuments()
    } catch (err) {
      setDocsError(extractV2Error(err, 'Could not run OCR & RAG indexing for this document.'))
    } finally {
      setProcessingId(null)
    }
  }

  return (
    <div className="glass-card card-pad flex-col gap-16" style={{ background: 'var(--surface-2)' }}>
      <div className="flex-between gap-12" style={{ flexWrap: 'wrap' }}>
        <div>
          <h3 style={{ margin: 0, fontSize: 17 }}>Supporting Documents &amp; OCR Review (FastAPI v2)</h3>
          <p className="text-sm text-dim" style={{ margin: '4px 0 0' }}>
            Campaign #{campaignId} {campaignTitle ? `(${campaignTitle})` : ''} · Attach PDF, PNG, or JPEG invoices/quotes (max 5 MB).
          </p>
        </div>
        <button
          type="button"
          className="btn btn-outline btn-sm"
          disabled={checkingHealth || loadingDocs}
          onClick={() => void probeHealth()}
        >
          {checkingHealth ? 'Checking v2…' : '↻ Check Service'}
        </button>
      </div>

      {checkingHealth && !health ? (
        <div className="text-sm text-dim">Checking FastAPI v2 document service availability…</div>
      ) : health && !health.available ? (
        <Alert type="info">
          <strong>FastAPI v2 document service is not connected right now.</strong> {health.detail} Your campaign #{campaignId} is saved safely in Flask; you can upload supporting invoices later from Dashboard once FastAPI v2 is running.
        </Alert>
      ) : !v2Connected ? (
        <div className="glass-card card-pad" style={{ background: 'var(--surface)' }}>
          <div className="text-sm text-dim mb-12">
            FastAPI v2 is online. Sign in once with your account credentials to upload encrypted invoices &amp; quotes for Campaign #{campaignId}.
          </div>
          {authError && <Alert type="danger">{authError}</Alert>}
          <form onSubmit={handleV2SignIn} className="flex-col gap-8" style={{ maxWidth: 420 }}>
            <div className="field" style={{ marginBottom: 4 }}>
              <label htmlFor="v2-doc-email">Account Email</label>
              <input
                id="v2-doc-email"
                type="email"
                required
                value={loginEmail}
                onChange={(e) => setLoginEmail(e.target.value)}
                placeholder="you@example.com"
              />
            </div>
            <PasswordField
              id="v2-doc-password"
              label="Account Password"
              value={loginPassword}
              onChange={(e) => setLoginPassword(e.target.value)}
              autoComplete="current-password"
            />
            <button type="submit" className="btn btn-primary btn-sm" disabled={authBusy}>
              {authBusy ? 'Connecting…' : 'Connect Document Uploader'}
            </button>
          </form>
        </div>
      ) : (
        <>
          {fileError && <Alert type="danger">{fileError}</Alert>}
          {uploadError && <Alert type="danger">{uploadError}</Alert>}
          {uploadMessage && <Alert type="success">{uploadMessage}</Alert>}
          {docsError && <Alert type="warning">{docsError}</Alert>}

          <form onSubmit={handleUpload} className="flex gap-8" style={{ flexWrap: 'wrap', alignItems: 'center' }}>
            <input
              aria-label="Choose supporting document file"
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
              onChange={(e) => {
                const f = e.target.files?.[0] || null
                setSelectedFile(f)
                setFileError(f ? validateDocumentFileClient(f) : '')
              }}
            />
            <button type="submit" className="btn btn-primary btn-sm" disabled={uploadBusy || !selectedFile}>
              {uploadBusy ? 'Uploading…' : 'Upload Supporting Document'}
            </button>
            <button
              type="button"
              className="btn btn-outline btn-sm"
              disabled={loadingDocs}
              onClick={() => void refreshDocuments()}
            >
              {loadingDocs ? 'Refreshing…' : 'Refresh Status'}
            </button>
          </form>

          {docs.length === 0 ? (
            <p className="text-sm text-dim" style={{ margin: 0 }}>
              No documents uploaded to FastAPI v2 for Campaign #{campaignId} yet.
            </p>
          ) : (
            <div className="flex-col gap-12">
              {docs.map((doc) => {
                const finding = doc.latest_finding
                return (
                  <div
                    key={doc.id}
                    className="glass-card card-pad"
                    style={{ background: 'var(--surface)', padding: '12px 14px' }}
                  >
                    <div className="flex-between gap-12" style={{ flexWrap: 'wrap' }}>
                      <div>
                        <strong style={{ color: 'var(--ink)' }}>{doc.original_filename}</strong>
                        <div className="text-sm text-dim mono">
                          {Math.max(1, Math.round(doc.file_size_bytes / 1024))} KB · {doc.mime_type}
                        </div>
                      </div>
                      <div className="flex gap-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
                        <span className={`badge ${OCR_BADGE_CLASS[doc.ocr_status] || 'badge-neutral'}`}>
                          OCR: {doc.ocr_status}
                        </span>
                        {isAdmin && doc.ocr_status !== 'completed' && (
                          <button
                            type="button"
                            className="btn btn-outline btn-sm"
                            disabled={processingId === doc.id}
                            onClick={() => void handleAdminOcrAndRag(doc.id)}
                          >
                            {processingId === doc.id ? 'Processing…' : 'Run OCR + RAG Index'}
                          </button>
                        )}
                      </div>
                    </div>

                    {doc.ocr_status === 'failed' && (
                      <div className="text-sm mt-8" style={{ color: 'var(--danger-bright)' }}>
                        OCR extraction failed. Manual administrator review is required.
                      </div>
                    )}

                    {finding && (
                      <div className="flex gap-12 mt-8 text-sm text-dim" style={{ flexWrap: 'wrap' }}>
                        <span>Review: <strong style={{ color: 'var(--ink)' }}>{finding.review_status}</strong></span>
                        {finding.extracted_amount != null && (
                          <span className="mono">
                            Extracted: {finding.extracted_currency === 'USD' ? '$' : ''}{formatInr(finding.extracted_amount)}
                          </span>
                        )}
                        {finding.issuer_name && <span>Issuer: {finding.issuer_name}</span>}
                        {finding.extracted_date && <span className="mono">Date: {finding.extracted_date}</span>}
                        {finding.confidence_score != null && (
                          <span className="mono">Confidence: {Math.round(finding.confidence_score * 100)}%</span>
                        )}
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          )}
        </>
      )}

      <div className="security-note" style={{ marginTop: 0 }}>
        <span>🛡</span>
        <span>
          OCR extraction and RAG indexing assist admin review only—never automatically verifying or approving a campaign.
        </span>
      </div>
    </div>
  )
}
