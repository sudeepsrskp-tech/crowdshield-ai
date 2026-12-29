import { useCallback, useEffect, useState, type FormEvent } from 'react'
import Alert from './Alert'
import PasswordField from './PasswordField'
import { EmptyState, ErrorState, LoadingState } from './StateView'
import { ConfirmModal } from './ui/ConfirmModal'
import { GlassCard } from './ui/GlassCard'
import { HashChip } from './ui/HashChip'
import { RiskGauge } from './ui/RiskGauge'
import { StatMetricCard } from './ui/StatMetricCard'
import { useToast } from './ui/ToastProvider'
import { formatInr } from '../utils/currency'
import {
  clearInvestigation,
  decideInvestigation,
  disconnectV2Session,
  expireV2Session,
  extractV2Error,
  generateCampaignBriefing,
  getBlockchainHealth,
  getBlockchainStatus,
  getCampaignGraphRisk,
  getLlmStatus,
  getMlStatus,
  hasV2Session,
  indexCampaignRag,
  isV2UnauthorizedError,
  listAdminBlockchainRecords,
  listCampaignDocuments,
  listInvestigations,
  listV2AdminCampaigns,
  loginV2Admin,
  processDocumentOcr,
  queryCampaignRag,
  reviewDocumentFinding,
  runInvestigation,
  searchCampaignRag,
  uploadCampaignDocument,
  verifyBlockchainRecord,
  verifyTransactionHash,
} from '../services/v2AdminService'
import { onV2Unauthorized } from '../services/v2Api'
import type {
  BlockchainHealthResponse,
  BlockchainRecordRead,
  BlockchainStatusResponse,
  BlockchainVerifyResponse,
  CampaignBriefingResponse,
  CampaignGraphRiskResponse,
  DocumentSummary,
  InvestigationRead,
  LLMStatusResponse,
  MlStatusResponse,
  RagIndexResponse,
  RagQueryResponse,
  RagSearchResponse,
  StoredDonationTxRead,
} from '../types/v2'

export interface CampaignOption {
  id: number
  title: string
  status?: string
}

export interface InvestigationWorkbenchProps {
  initialCampaignId?: number
  campaignOptions?: CampaignOption[]
}

type SectionKey = 'all' | 'ml' | 'docs' | 'rag' | 'agent' | 'chain'

const SECTION_FILTERS: Array<{ id: SectionKey; label: string }> = [
  { id: 'all', label: 'All Modules' },
  { id: 'ml', label: 'ML & Graph' },
  { id: 'docs', label: 'Documents & OCR' },
  { id: 'rag', label: 'RAG & Briefing' },
  { id: 'agent', label: 'LangGraph Agent' },
  { id: 'chain', label: 'Sepolia Verifier' },
]

const BADGE_CLASS: Record<string, string> = {
  verified: 'badge-verified',
  confirmed_match: 'badge-verified',
  approved: 'badge-verified',
  completed: 'badge-verified',
  pending: 'badge-pending',
  pending_review: 'badge-pending',
  draft_ready: 'badge-pending',
  needs_info: 'badge-pending',
  uncertain: 'badge-pending',
  mismatch: 'badge-danger',
  confirmed_mismatch: 'badge-danger',
  failed: 'badge-danger',
  rejected: 'badge-danger',
}

export default function InvestigationWorkbench({
  initialCampaignId = 1,
  campaignOptions = [],
}: InvestigationWorkbenchProps) {
  const { showToast } = useToast()

  const [connected, setConnected] = useState<boolean>(() => hasV2Session())
  const [authEmail, setAuthEmail] = useState('')
  const [authPassword, setAuthPassword] = useState('')
  const [authBusy, setAuthBusy] = useState(false)
  const [authError, setAuthError] = useState('')

  const [campaignId, setCampaignId] = useState<number>(initialCampaignId)
  const [campaignInput, setCampaignInput] = useState<string>(String(initialCampaignId))
  const [v2CampaignOptions, setV2CampaignOptions] = useState<CampaignOption[]>([])
  const [activeSection, setActiveSection] = useState<SectionKey>('all')

  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [actionBanner, setActionBanner] = useState<{ type: 'success' | 'info' | 'warning' | 'danger'; text: string } | null>(null)

  const [mlStatus, setMlStatus] = useState<MlStatusResponse | null>(null)
  const [llmStatus, setLlmStatus] = useState<LLMStatusResponse | null>(null)
  const [graphRisk, setGraphRisk] = useState<CampaignGraphRiskResponse | null>(null)
  const [documents, setDocuments] = useState<DocumentSummary[]>([])
  const [investigations, setInvestigations] = useState<InvestigationRead[]>([])
  const [blockchainStatus, setBlockchainStatus] = useState<BlockchainStatusResponse | null>(null)
  const [blockchainHealth, setBlockchainHealth] = useState<BlockchainHealthResponse | null>(null)
  const [blockchainHealthBusy, setBlockchainHealthBusy] = useState(false)
  const [blockchainRecords, setBlockchainRecords] = useState<BlockchainRecordRead[]>([])
  const [storedDonationHashes, setStoredDonationHashes] = useState<StoredDonationTxRead[]>([])
  const [customTxHash, setCustomTxHash] = useState('')
  const [txVerifyBusy, setTxVerifyBusy] = useState(false)
  const [verifyOutcome, setVerifyOutcome] = useState<BlockchainVerifyResponse | null>(null)

  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [uploadBusy, setUploadBusy] = useState(false)

  const [ragQuery, setRagQuery] = useState('Verify invoice amount, vendor identity, and conflicting quotes')
  const [ragIndexSummary, setRagIndexSummary] = useState<RagIndexResponse | null>(null)
  const [ragSearchRes, setRagSearchRes] = useState<RagSearchResponse | null>(null)
  const [ragQueryRes, setRagQueryRes] = useState<RagQueryResponse | null>(null)
  const [briefingRes, setBriefingRes] = useState<CampaignBriefingResponse | null>(null)
  const [ragError, setRagError] = useState<string | null>(null)

  const [agentQuestion, setAgentQuestion] = useState(
    'Aggregate campaign metadata, donation velocity, ML/graph leads, and document evidence for review.',
  )
  const [useLlmSynthesis, setUseLlmSynthesis] = useState(false)
  const [agentBusy, setAgentBusy] = useState(false)
  const [decisionNotesById, setDecisionNotesById] = useState<Record<number, string>>({})
  const [clearTarget, setClearTarget] = useState<InvestigationRead | null>(null)
  const [clearingId, setClearingId] = useState<number | null>(null)

  const loadWorkspaceData = useCallback(async (targetId: number) => {
    setLoading(true)
    setLoadError('')
    try {
      const [mlRes, graphRes, docsRes, invRes, bcStatusRes, bcRecordsRes, llmRes, v2CampRes] = await Promise.all([
        getMlStatus(),
        getCampaignGraphRisk(targetId),
        listCampaignDocuments(targetId),
        listInvestigations(targetId),
        getBlockchainStatus(),
        listAdminBlockchainRecords(targetId),
        getLlmStatus().catch(() => null),
        listV2AdminCampaigns().catch(() => null),
      ])
      setMlStatus(mlRes)
      setLlmStatus(llmRes)
      if (llmRes && !llmRes.configured) {
        setUseLlmSynthesis(false)
      }
      if (v2CampRes?.items?.length) {
        setV2CampaignOptions(v2CampRes.items.map((c) => ({ id: c.id, title: c.title, status: c.status })))
      }
      setGraphRisk(graphRes)
      setDocuments(docsRes.items)
      setInvestigations(invRes.items)
      setBlockchainStatus(bcStatusRes)
      setBlockchainRecords(bcRecordsRes.items)
      setStoredDonationHashes(bcRecordsRes.stored_donation_hashes || [])
      setRagIndexSummary(null)
      setRagSearchRes(null)
      setRagQueryRes(null)
      setBriefingRes(null)
      setRagError(null)
    } catch (err) {
      if (isV2UnauthorizedError(err)) {
        const msg = extractV2Error(err, 'Your FastAPI v2 session expired. Please sign in again.')
        expireV2Session(msg)
        return
      }
      const status = (err as { response?: { status?: number } })?.response?.status
      if (status === 404) {
        const v2Camps = await listV2AdminCampaigns().catch(() => null)
        if (v2Camps?.items?.length) {
          setV2CampaignOptions(v2Camps.items.map((c) => ({ id: c.id, title: c.title, status: c.status })))
        }
        setLoadError(
          `Campaign #${targetId} was not found in FastAPI v2's database (DATABASE_URL). ` +
            'Select a campaign from the dropdown above or run "python backend/v2_sync.py" to sync older MySQL campaigns into FastAPI v2.',
        )
        return
      }
      const msg = extractV2Error(err, 'Could not load FastAPI v2 investigation telemetry.')
      setLoadError(msg)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    return onV2Unauthorized((msg) => {
      setConnected(false)
      setAuthError(msg)
      setActionBanner(null)
      showToast({ type: 'warning', title: 'FastAPI v2 session expired', message: msg })
    })
  }, [showToast])

  useEffect(() => {
    setVerifyOutcome(null)
    setBlockchainHealth(null)
    if (connected && campaignId >= 1) {
      void loadWorkspaceData(campaignId)
    }
  }, [connected, campaignId, loadWorkspaceData])

  const handleV2Login = async (e: FormEvent) => {
    e.preventDefault()
    setAuthError('')
    setAuthBusy(true)
    try {
      await loginV2Admin(authEmail, authPassword)
      setAuthPassword('')
      setConnected(true)
      showToast({ type: 'success', title: 'AI Workspace connected', message: 'FastAPI v2 admin session active.' })
    } catch (err) {
      setAuthError(extractV2Error(err, 'Could not authenticate with FastAPI v2 admin endpoint.'))
    } finally {
      setAuthBusy(false)
    }
  }

  const handleDisconnect = () => {
    disconnectV2Session()
    setConnected(false)
    setMlStatus(null)
    setLlmStatus(null)
    setGraphRisk(null)
    setDocuments([])
    setInvestigations([])
    setBlockchainRecords([])
    setStoredDonationHashes([])
    setBlockchainHealth(null)
    setVerifyOutcome(null)
    setCustomTxHash('')
    setRagIndexSummary(null)
    setRagSearchRes(null)
    setRagQueryRes(null)
    setBriefingRes(null)
    setRagError(null)
    setActionBanner(null)
  }

  const handleSelectCampaign = (e: FormEvent) => {
    e.preventDefault()
    const parsed = Number(campaignInput)
    if (!Number.isInteger(parsed) || parsed < 1) {
      setActionBanner({ type: 'warning', text: 'Enter a valid positive campaign ID.' })
      return
    }
    setCampaignId(parsed)
  }

  const runAction = async (fn: () => Promise<void>, onError?: (msg: string) => void) => {
    setActionBanner(null)
    try {
      await fn()
    } catch (err) {
      if (isV2UnauthorizedError(err)) {
        const msg = extractV2Error(err, 'Your FastAPI v2 session expired. Please sign in again.')
        expireV2Session(msg)
        return
      }
      const msg = extractV2Error(err)
      onError?.(msg)
      setActionBanner({ type: 'danger', text: msg })
      showToast({ type: 'danger', title: 'Workspace action failed', message: msg })
    }
  }

  const handleDocumentUpload = async (e: FormEvent) => {
    e.preventDefault()
    if (!selectedFile) return
    setUploadBusy(true)
    try {
      await runAction(async () => {
        const uploaded = await uploadCampaignDocument(campaignId, selectedFile)
        setActionBanner({
          type: 'success',
          text: `Uploaded ${uploaded.original_filename} cleanly (status: ${uploaded.ocr_status}).`,
        })
        showToast({ type: 'success', title: 'Document uploaded', message: uploaded.original_filename })
        setSelectedFile(null)
        await loadWorkspaceData(campaignId)
      })
    } finally {
      setUploadBusy(false)
    }
  }

  const showSection = (key: SectionKey) => activeSection === 'all' || activeSection === key

  if (!connected) {
    return (
      <GlassCard
        title="Connect FastAPI v2 AI Investigation Session"
        subtitle="Sign in with administrator credentials (/api/v2/auth/login) to access ML v2, OCR, RAG, LangGraph, and Sepolia verifier."
        badge={<span className="badge badge-violet">JWT + SHA-256 PoW</span>}
        className="w-full"
      >
        <div style={{ maxWidth: 480 }}>
          {authError && (
            <div className="mb-16">
              <Alert type="danger">{authError}</Alert>
            </div>
          )}
          <form onSubmit={handleV2Login} className="flex-col gap-8">
            <div className="field">
              <label htmlFor="v2-admin-email">Admin Email</label>
              <input
                id="v2-admin-email"
                type="email"
                required
                value={authEmail}
                onChange={(e) => setAuthEmail(e.target.value)}
                placeholder="admin@example.com"
              />
            </div>
            <PasswordField
              id="v2-admin-password"
              label="Admin Password"
              value={authPassword}
              onChange={(e) => setAuthPassword(e.target.value)}
              autoComplete="current-password"
            />
            <button type="submit" className="btn btn-primary btn-block" disabled={authBusy}>
              {authBusy && <span className="spinner" />}
              {authBusy ? 'Solving PoW & Authenticating…' : 'Connect AI Investigation Workspace'}
            </button>
          </form>
        </div>
      </GlassCard>
    )
  }

  const handleConfirmClearInvestigation = async () => {
    if (!clearTarget || clearingId !== null) return
    const targetId = clearTarget.id
    setClearingId(targetId)
    try {
      await runAction(async () => {
        const res = await clearInvestigation(targetId)
        try {
          const refreshed = await listInvestigations(campaignId)
          setInvestigations(refreshed.items)
        } catch {
          setInvestigations((prev) => prev.filter((item) => item.id !== targetId))
        }
        setClearTarget(null)
        setActionBanner({ type: 'success', text: res.message })
        showToast({ type: 'success', title: 'Investigation cleared', message: res.message })
      })
    } finally {
      setClearingId(null)
    }
  }

  return (
    <div className="flex-col gap-24">
      <ConfirmModal
        open={Boolean(clearTarget)}
        title="Clear Investigation Results?"
        message="Are you sure you want to permanently clear this investigation and its generated results?"
        confirmLabel="Clear Investigation"
        tone="danger"
        busy={clearingId !== null}
        onConfirm={() => void handleConfirmClearInvestigation()}
        onCancel={() => {
          if (clearingId === null) setClearTarget(null)
        }}
      />
      <GlassCard padded>
        <div className="flex-between" style={{ flexWrap: 'wrap', gap: 12 }}>
          <form onSubmit={handleSelectCampaign} className="flex gap-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
            <label htmlFor="inv-campaign-id" className="text-sm" style={{ fontWeight: 600, color: 'var(--ink)' }}>
              Inspect Campaign ID:
            </label>
            {(v2CampaignOptions.length > 0 ? v2CampaignOptions : campaignOptions).length > 0 && (
              <select
                aria-label="Choose campaign"
                className="select-pill"
                value={String(campaignId)}
                onChange={(e) => {
                  setCampaignInput(e.target.value)
                  setCampaignId(Number(e.target.value))
                }}
              >
                {(v2CampaignOptions.length > 0 ? v2CampaignOptions : campaignOptions).map((c) => (
                  <option key={c.id} value={c.id}>
                    #{c.id} — {c.title} {c.status ? `(${c.status})` : ''}
                  </option>
                ))}
              </select>
            )}
            <input
              id="inv-campaign-id"
              type="number"
              min={1}
              value={campaignInput}
              onChange={(e) => setCampaignInput(e.target.value)}
              className="select-pill mono"
              style={{ width: 92 }}
            />
            <button type="submit" className="btn btn-primary btn-sm">Load Campaign</button>
            <button
              type="button"
              className="btn btn-outline btn-sm"
              onClick={() => void loadWorkspaceData(campaignId)}
              disabled={loading}
            >
              Refresh All
            </button>
          </form>

          <button type="button" className="btn btn-outline btn-sm" onClick={handleDisconnect}>
            Disconnect v2 Session
          </button>
        </div>

        <div className="flex gap-8 mt-16" style={{ flexWrap: 'wrap' }} role="tablist" aria-label="AI modules">
          {SECTION_FILTERS.map((item) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={activeSection === item.id}
              className={`btn btn-sm ${activeSection === item.id ? 'btn-primary' : 'btn-outline'}`}
              onClick={() => setActiveSection(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>
      </GlassCard>

      {actionBanner && <Alert type={actionBanner.type}>{actionBanner.text}</Alert>}

      {loading && (
        <LoadingState
          variant="skeleton"
          message={`Loading CrowdShield AI evidence for Campaign #${campaignId}…`}
        />
      )}

      {!loading && loadError && (
        <ErrorState
          message={loadError}
          onRetry={() => void loadWorkspaceData(campaignId)}
        />
      )}

      {!loading && !loadError && graphRisk && (
        <>
          {showSection('ml') && (
            <GlassCard
              title={`1. ML Anomaly & NetworkX Graph Leads — ${graphRisk.campaign_title}`}
              subtitle={graphRisk.disclaimer}
              badge={<span className="badge badge-pending">{mlStatus?.model_version || 'iforest-v2'} · Uncalibrated Lead Only</span>}
            >
              <div className="grid-3 mb-16">
                <StatMetricCard label="Paid Donations" value={graphRisk.donation_count} tone="cyan" icon="◈" />
                <StatMetricCard label="Verified INR Volume" value={formatInr(graphRisk.total_inr)} tone="violet" icon="₹" />
                <StatMetricCard label="Unique Donors" value={graphRisk.unique_donors} tone="verified" icon="✓" />
                <StatMetricCard
                  label="Creator Self-Donations"
                  value={graphRisk.self_donation_count}
                  tone={graphRisk.self_donation_count > 0 ? 'danger' : 'verified'}
                  icon="⚠"
                />
                <div className="grid-span-2">
                  <RiskGauge
                    score={graphRisk.donor_concentration_ratio}
                    riskLevel={graphRisk.donor_concentration_ratio >= 0.6 ? 'High' : graphRisk.donor_concentration_ratio >= 0.35 ? 'Medium' : 'Low'}
                    label="Top Donor Concentration Ratio"
                    note="Concentration & graph signals highlight coordination leads only — never automatic proof of fraud."
                  />
                </div>
              </div>

              <div className="flex gap-8" style={{ flexWrap: 'wrap', alignItems: 'center' }}>
                <strong className="text-sm">Graph Signals:</strong>
                {graphRisk.graph_signals.length === 0 ? (
                  <span className="badge badge-verified">No graph concentration or self-funding flags</span>
                ) : (
                  graphRisk.graph_signals.map((sig) => (
                    <span key={sig} className="badge badge-danger">{sig}</span>
                  ))
                )}
                {mlStatus?.evaluation_metrics?.pr_auc !== undefined && (
                  <span className="text-sm text-dim mono">
                    Holdout PR-AUC: {String(mlStatus.evaluation_metrics.pr_auc)}
                  </span>
                )}
              </div>
            </GlassCard>
          )}

          {showSection('docs') && (
            <GlassCard
              title={`2. Private Supporting Documents & OCR Findings (${documents.length})`}
              subtitle="Upload proof PDF/PNG/JPEG privately to trigger Tesseract/pypdf extraction and admin review."
            >
              <form onSubmit={handleDocumentUpload} className="flex gap-8 mb-16" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
                <input
                  type="file"
                  aria-label="Upload proof document"
                  accept=".pdf,.png,.jpg,.jpeg"
                  onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
                  style={{ fontSize: 13, color: 'var(--text-dim)' }}
                />
                <button type="submit" className="btn btn-outline btn-sm" disabled={!selectedFile || uploadBusy}>
                  {uploadBusy ? 'Uploading…' : 'Upload & Queue OCR'}
                </button>
              </form>

              {documents.length === 0 ? (
                <EmptyState
                  icon="📄"
                  title="No uploaded proof documents"
                  message="This campaign has no supporting PDF bills or images stored privately yet."
                />
              ) : (
                <div className="table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Filename</th>
                        <th>OCR Status</th>
                        <th>Extracted Amount</th>
                        <th>Confidence</th>
                        <th>Review Status</th>
                        <th>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {documents.map((d) => {
                        const f = d.latest_finding
                        return (
                          <tr key={d.id}>
                            <td>
                              <div style={{ fontWeight: 600, color: 'var(--ink)' }}>{d.original_filename}</div>
                              {f?.mismatch_notes && <div className="text-sm text-dim">{f.mismatch_notes}</div>}
                            </td>
                            <td><span className={`badge ${BADGE_CLASS[d.ocr_status] || 'badge-neutral'}`}>{d.ocr_status}</span></td>
                            <td className="mono">
                              {f?.extracted_amount != null
                                ? `${f.extracted_amount} ${f.extracted_currency || ''}`
                                : '—'}
                            </td>
                            <td className="mono">
                              {f?.confidence_score != null ? `${(f.confidence_score * 100).toFixed(0)}%` : '—'}
                            </td>
                            <td>
                              <span className={`badge ${BADGE_CLASS[f?.review_status || 'pending_review'] || 'badge-neutral'}`}>
                                {f?.review_status || 'pending_ocr'}
                              </span>
                            </td>
                            <td>
                              <div className="flex gap-8" style={{ flexWrap: 'wrap' }}>
                                <button
                                  type="button"
                                  className="btn btn-outline btn-sm"
                                  onClick={() => void runAction(async () => {
                                    await processDocumentOcr(d.id)
                                    const msg = `Processed OCR for ${d.original_filename}.`
                                    setActionBanner({ type: 'info', text: msg })
                                    showToast({ type: 'info', title: 'OCR Complete', message: msg })
                                    await loadWorkspaceData(campaignId)
                                  })}
                                >
                                  Run OCR
                                </button>
                                {f && (
                                  <>
                                    <button
                                      type="button"
                                      className="btn btn-verified btn-sm"
                                      onClick={() => void runAction(async () => {
                                        const res = await reviewDocumentFinding(f.id, 'confirmed_match', 'Verified in AI Workspace')
                                        setActionBanner({ type: 'success', text: res.message })
                                        showToast({ type: 'success', title: 'Document confirmed', message: res.message })
                                        await loadWorkspaceData(campaignId)
                                      })}
                                    >
                                      Confirm Match
                                    </button>
                                    <button
                                      type="button"
                                      className="btn btn-danger btn-sm"
                                      onClick={() => void runAction(async () => {
                                        const res = await reviewDocumentFinding(f.id, 'confirmed_mismatch', 'Mismatch flagged in AI Workspace')
                                        setActionBanner({ type: 'warning', text: res.message })
                                        showToast({ type: 'warning', title: 'Mismatch flagged', message: res.message })
                                        await loadWorkspaceData(campaignId)
                                      })}
                                    >
                                      Flag Mismatch
                                    </button>
                                  </>
                                )}
                              </div>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </GlassCard>
          )}

          {showSection('rag') && (
            <GlassCard
              title="3. RAG Evidence Search, Citations & Bounded Briefing"
              subtitle="Campaign-isolated retrieval over pgvector or local 384-d hash embeddings with prompt-injection guards."
              headerAction={
                <button
                  type="button"
                  className="btn btn-outline btn-sm"
                  onClick={() => void runAction(async () => {
                    setRagError(null)
                    const res = await indexCampaignRag(campaignId)
                    setRagIndexSummary(res)
                    const processed = res.documents_processed ?? res.documents_indexed
                    const stored = res.chunks_stored ?? res.chunks_created
                    const text = `Indexed ${res.documents_indexed} completed doc(s) into ${res.chunks_created} chunks (${res.embedding_backend}). Processed ${processed}, stored ${stored} chunks.`
                    setActionBanner({ type: 'success', text })
                    showToast({ type: 'success', title: 'RAG Index Updated', message: text })
                  })}
                >
                  Index Campaign Docs
                </button>
              }
            >
              {llmStatus && !llmStatus.configured && (
                <div className="mb-12">
                  <Alert type="info">
                    &ldquo;Search Chunks (Offline)&rdquo; works locally without an API key. {llmStatus.configuration_message || 'Set LLM_API_KEY in backend/.env'} to use &ldquo;Ask Grounded RAG (LLM)&rdquo; or &ldquo;Generate Bounded Briefing&rdquo;.
                  </Alert>
                </div>
              )}
              <div className="flex gap-8" style={{ flexWrap: 'wrap' }}>
                <input
                  aria-label="RAG evidence query"
                  className="search-input"
                  style={{ maxWidth: '100%' }}
                  value={ragQuery}
                  onChange={(e) => setRagQuery(e.target.value)}
                />
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => void runAction(async () => {
                    setRagError(null)
                    const res = await searchCampaignRag(campaignId, ragQuery)
                    setRagSearchRes(res)
                  }, setRagError)}
                >
                  Search Chunks (Offline)
                </button>
                <button
                  type="button"
                  className="btn btn-outline btn-sm"
                  disabled={Boolean(llmStatus && !llmStatus.configured)}
                  title={llmStatus && !llmStatus.configured ? 'Set LLM_API_KEY in backend/.env to enable LLM RAG synthesis.' : undefined}
                  onClick={() => void runAction(async () => {
                    setRagError(null)
                    const res = await queryCampaignRag(campaignId, ragQuery)
                    setRagQueryRes(res)
                  }, setRagError)}
                >
                  Ask Grounded RAG (LLM)
                </button>
                <button
                  type="button"
                  className="btn btn-outline btn-sm"
                  disabled={Boolean(llmStatus && !llmStatus.configured)}
                  title={llmStatus && !llmStatus.configured ? 'Set LLM_API_KEY in backend/.env to enable LLM briefings.' : undefined}
                  onClick={() => void runAction(async () => {
                    setRagError(null)
                    const res = await generateCampaignBriefing(campaignId, ragQuery)
                    setBriefingRes(res)
                  }, setRagError)}
                >
                  Generate Bounded Briefing
                </button>
              </div>

              {ragError && (
                <div className="mt-12">
                  <Alert type="danger">{ragError}</Alert>
                </div>
              )}

              {ragIndexSummary && (
                <div className="glass-card card-pad mt-16" style={{ background: 'var(--surface-2)' }} aria-label="RAG Indexing Summary">
                  <div className="flex-between gap-12" style={{ flexWrap: 'wrap' }}>
                    <strong className="text-sm" style={{ color: 'var(--ink)' }}>Indexing Summary</strong>
                    <span className="text-sm mono text-dim">{ragIndexSummary.embedding_backend}</span>
                  </div>
                  <div className="grid-stats mt-12">
                    <div className="glass-card card-pad">
                      <span className="text-sm text-dim">Documents processed</span>
                      <div className="text-lg font-semibold mt-4">
                        {ragIndexSummary.documents_processed ?? ragIndexSummary.documents_indexed}
                      </div>
                    </div>
                    <div className="glass-card card-pad">
                      <span className="text-sm text-dim">Chunks created</span>
                      <div className="text-lg font-semibold mt-4">{ragIndexSummary.chunks_created}</div>
                    </div>
                    <div className="glass-card card-pad">
                      <span className="text-sm text-dim">Embeddings generated</span>
                      <div className="text-lg font-semibold mt-4">
                        {ragIndexSummary.embeddings_generated ?? ragIndexSummary.chunks_created}
                      </div>
                    </div>
                    <div className="glass-card card-pad">
                      <span className="text-sm text-dim">Chunks stored</span>
                      <div className="text-lg font-semibold mt-4">
                        {ragIndexSummary.chunks_stored ?? ragIndexSummary.chunks_created}
                      </div>
                    </div>
                    <div className="glass-card card-pad">
                      <span className="text-sm text-dim">Failed documents</span>
                      <div className="text-lg font-semibold mt-4">
                        {ragIndexSummary.failed_documents ?? ragIndexSummary.skipped_unready_documents}
                      </div>
                    </div>
                  </div>
                  {ragIndexSummary.failed_document_details && ragIndexSummary.failed_document_details.length > 0 && (
                    <ul className="text-sm text-dim mt-12" style={{ paddingLeft: 18 }}>
                      {ragIndexSummary.failed_document_details.map((fd) => (
                        <li key={fd.document_id}>
                          Document #{fd.document_id} ({fd.filename}) — {fd.ocr_status}: {fd.reason}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}

              {ragSearchRes && (
                <div className="flex-col gap-8 mt-16">
                  <p className="text-sm text-dim">
                    Searched {ragSearchRes.total_chunks_searched} campaign-authorized chunks ({ragSearchRes.embedding_backend}).
                  </p>
                  {ragSearchRes.has_sufficient_evidence && ragSearchRes.status_note && (
                    <Alert type="info">{ragSearchRes.status_note}</Alert>
                  )}
                  {!ragSearchRes.has_sufficient_evidence ? (
                    <Alert type="info">
                      {ragSearchRes.status_note
                        ? `${ragSearchRes.status_note} No relevant evidence chunks matched that query above threshold.`
                        : 'No relevant evidence chunks matched that query above threshold.'}
                    </Alert>
                  ) : (
                    ragSearchRes.citations.map((c) => (
                      <div key={c.chunk_id} className="glass-card card-pad" style={{ background: 'var(--surface-2)' }}>
                        <div className="flex-between gap-12" style={{ flexWrap: 'wrap' }}>
                          <strong className="text-sm" style={{ color: 'var(--ink)' }}>
                            [{c.original_filename} · chunk #{c.chunk_index} · id={c.chunk_id}]
                          </strong>
                          <span className="text-sm mono" style={{ color: 'var(--cyan-2)' }}>
                            Similarity: {c.similarity.toFixed(3)} · {c.finding_review_status}
                          </span>
                        </div>
                        <p className="text-sm mt-8" style={{ color: 'var(--text)' }}>{c.chunk_text}</p>
                        {c.contains_untrusted_directive && (
                          <span className="badge badge-danger mt-8">Untrusted Injection Directive Detected</span>
                        )}
                      </div>
                    ))
                  )}
                </div>
              )}

              {ragQueryRes && (
                <div className="glass-card card-pad mt-16" style={{ borderColor: 'var(--cyan-2)' }}>
                  {ragQueryRes.untrusted_directive_detected && (
                    <Alert type="warning">Prompt-injection imperatives inside evidence were neutralized cleanly.</Alert>
                  )}
                  <p style={{ fontWeight: 600, color: 'var(--ink)' }}>{ragQueryRes.answer.answer}</p>
                  <p className="text-sm text-dim mt-8">
                    Cited chunk IDs: <span className="mono">{ragQueryRes.answer.cited_chunk_ids.join(', ') || 'none'}</span> ·{' '}
                    Grounded: {String(ragQueryRes.answer.grounded)}
                  </p>
                </div>
              )}

              {briefingRes && (
                <div className="glass-card card-pad mt-16" style={{ borderColor: 'var(--accent-2)' }}>
                  <div className="flex-between mb-16">
                    <strong style={{ color: 'var(--ink)' }}>Structured Bounded LLM Briefing ({briefingRes.model})</strong>
                    <span className="badge badge-violet">Temp {briefingRes.temperature}</span>
                  </div>
                  {briefingRes.untrusted_directive_detected && (
                    <Alert type="warning">Injection instructions inside campaign content were ignored safely.</Alert>
                  )}
                  <p className="text-sm" style={{ color: 'var(--text)' }}>{briefingRes.briefing.evidence_summary}</p>
                  {briefingRes.briefing.recommended_admin_checks.length > 0 && (
                    <ul className="text-sm text-dim mt-8" style={{ paddingLeft: 20 }}>
                      {briefingRes.briefing.recommended_admin_checks.map((chk) => <li key={chk}>{chk}</li>)}
                    </ul>
                  )}
                </div>
              )}
            </GlassCard>
          )}

          {showSection('agent') && (
            <GlassCard
              title="4. LangGraph Investigation Agent & Human Review Gate"
              subtitle="Read-only stateful graph collects signals and pauses at a mandatory human approval gate."
              badge={<span className="badge badge-violet">Human Final Decision</span>}
            >
              {llmStatus && !llmStatus.configured && (
                <div className="mb-16">
                  <Alert type="info">
                    Optional LLM summary is offline ({llmStatus.configuration_message || 'Set LLM_API_KEY in backend/.env'}). Click &ldquo;Run Investigation Agent&rdquo; to generate the full LangGraph evidence draft using local deterministic synthesis.
                  </Alert>
                </div>
              )}
              <div className="flex gap-8 mb-16" style={{ flexWrap: 'wrap', alignItems: 'center' }}>
                <input
                  aria-label="Investigation prompt"
                  className="search-input"
                  style={{ maxWidth: '100%' }}
                  value={agentQuestion}
                  onChange={(e) => setAgentQuestion(e.target.value)}
                />
                <label
                  className="flex gap-8 text-sm"
                  style={{
                    alignItems: 'center',
                    color: llmStatus && !llmStatus.configured ? 'var(--text-muted)' : 'var(--text-dim)',
                    cursor: llmStatus && !llmStatus.configured ? 'not-allowed' : 'pointer',
                  }}
                  title={
                    llmStatus && !llmStatus.configured
                      ? llmStatus.configuration_message || 'Set LLM_API_KEY in backend/.env to enable optional LLM synthesis.'
                      : undefined
                  }
                >
                  <input
                    type="checkbox"
                    aria-label="Use LLM Summary"
                    checked={llmStatus && !llmStatus.configured ? false : useLlmSynthesis}
                    disabled={Boolean(llmStatus && !llmStatus.configured)}
                    onChange={(e) => setUseLlmSynthesis(e.target.checked)}
                  />
                  Use LLM Summary {llmStatus && !llmStatus.configured ? '(Unavailable: set LLM_API_KEY)' : ''}
                </label>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={agentBusy}
                  onClick={() => void runAction(async () => {
                    setAgentBusy(true)
                    try {
                      const effectiveUseLlm = Boolean(llmStatus && !llmStatus.configured ? false : useLlmSynthesis)
                      const created = await runInvestigation(campaignId, agentQuestion, effectiveUseLlm)
                      setInvestigations((prev) => [created, ...prev.filter((i) => i.id !== created.id)])
                      const text = `LangGraph draft #${created.id} ready via '${created.route_branch}' (pending human decision).`
                      setActionBanner({ type: 'success', text })
                      showToast({ type: 'info', title: 'Investigation draft ready', message: text })
                    } finally {
                      setAgentBusy(false)
                    }
                  })}
                >
                  {agentBusy ? 'Running Agent Graph…' : 'Run Investigation Agent'}
                </button>
              </div>

              {investigations.length === 0 ? (
                <EmptyState
                  icon="🧭"
                  title="No investigation drafts yet"
                  message="Click 'Run Investigation Agent' to execute the read-only LangGraph workflow across all signals."
                />
              ) : (
                <div className="flex-col gap-16">
                  {investigations.map((inv) => (
                    <div
                      key={inv.id}
                      className="glass-card card-pad flex-col gap-12"
                      style={{ background: 'var(--surface-2)', borderLeft: '4px solid var(--accent-2)' }}
                    >
                      <div className="flex-between" style={{ flexWrap: 'wrap', gap: 8 }}>
                        <div className="flex gap-8" style={{ alignItems: 'center' }}>
                          <strong style={{ color: 'var(--ink)' }}>Case #{inv.id}</strong>
                          {inv.route_branch && <span className="badge badge-neutral">{inv.route_branch}</span>}
                        </div>
                        <div className="flex gap-8">
                          <span className={`badge ${BADGE_CLASS[inv.status] || 'badge-pending'}`}>Workflow: {inv.status}</span>
                          <span className={`badge ${BADGE_CLASS[inv.human_decision] || 'badge-pending'}`}>
                            Human Decision: {inv.human_decision}
                          </span>
                        </div>
                      </div>

                      {inv.untrusted_directive_detected && (
                        <Alert type="warning">
                          Untrusted prompt-injection text was detected and ignored. Campaign state was NOT modified automatically.
                        </Alert>
                      )}

                      {inv.step_trace.length > 0 && (
                        <div className="flex gap-8" style={{ flexWrap: 'wrap', alignItems: 'center' }}>
                          <span className="text-sm text-faint">Step trace:</span>
                          {inv.step_trace.map((st, idx) => (
                            <span key={`${st}-${idx}`} className="badge badge-cyan mono" style={{ textTransform: 'none' }}>
                              {idx + 1}. {st}
                            </span>
                          ))}
                        </div>
                      )}

                      <p className="text-sm" style={{ color: 'var(--text)' }}>{inv.summary}</p>

                      {inv.open_questions.length > 0 && (
                        <div>
                          <strong className="text-sm">Open Human Verification Questions:</strong>
                          <ul className="text-sm text-dim" style={{ marginTop: 4, paddingLeft: 20 }}>
                            {inv.open_questions.map((q) => <li key={q}>{q}</li>)}
                          </ul>
                        </div>
                      )}

                      {inv.uncertainty_notes && (
                        <p className="text-sm text-dim"><strong>Uncertainty Note:</strong> {inv.uncertainty_notes}</p>
                      )}

                      <div className="flex gap-8" style={{ flexWrap: 'wrap', alignItems: 'center' }}>
                        <input
                          aria-label={`Decision notes for investigation ${inv.id}`}
                          className="search-input"
                          style={{ maxWidth: '100%' }}
                          placeholder="Optional admin decision notes…"
                          value={decisionNotesById[inv.id] ?? ''}
                          onChange={(e) => setDecisionNotesById((prev) => ({ ...prev, [inv.id]: e.target.value }))}
                        />
                        <button
                          type="button"
                          className="btn btn-verified btn-sm"
                          onClick={() => void runAction(async () => {
                            const updated = await decideInvestigation(inv.id, 'approved', decisionNotesById[inv.id] || '')
                            setInvestigations((prev) => prev.map((x) => (x.id === inv.id ? updated : x)))
                            const msg = `Case #${inv.id} marked Approved by human admin.`
                            setActionBanner({ type: 'success', text: msg })
                            showToast({ type: 'success', title: 'Decision recorded', message: msg })
                          })}
                        >
                          Human: Approve Case
                        </button>
                        <button
                          type="button"
                          className="btn btn-outline btn-sm"
                          onClick={() => void runAction(async () => {
                            const updated = await decideInvestigation(inv.id, 'needs_info', decisionNotesById[inv.id] || '')
                            setInvestigations((prev) => prev.map((x) => (x.id === inv.id ? updated : x)))
                            setActionBanner({ type: 'info', text: `Case #${inv.id} marked Needs Info.` })
                          })}
                        >
                          Human: Needs Info
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          onClick={() => void runAction(async () => {
                            const updated = await decideInvestigation(inv.id, 'rejected', decisionNotesById[inv.id] || '')
                            setInvestigations((prev) => prev.map((x) => (x.id === inv.id ? updated : x)))
                            setActionBanner({ type: 'warning', text: `Case #${inv.id} marked Rejected by human admin.` })
                          })}
                        >
                          Human: Reject Case
                        </button>
                        {(inv.status === 'failed' ||
                          (inv.status === 'completed' && inv.human_decision !== 'pending') ||
                          ['approved', 'rejected', 'needs_info'].includes(inv.human_decision)) && (
                          <button
                            type="button"
                            className="btn btn-danger btn-sm"
                            disabled={clearingId === inv.id}
                            onClick={() => setClearTarget(inv)}
                          >
                            Clear Investigation
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </GlassCard>
          )}

          {showSection('chain') && (
            <GlassCard
              title={`5. Sepolia Blockchain Receipt Verification (${blockchainRecords.length + storedDonationHashes.length})`}
              subtitle={blockchainStatus?.disclaimer}
              badge={
                blockchainStatus ? (
                  <span className={`badge ${blockchainStatus.rpc_configured ? 'badge-verified' : 'badge-pending'}`}>
                    {blockchainStatus.network} (Chain {blockchainStatus.chain_id}) ·{' '}
                    {blockchainStatus.rpc_configured ? 'RPC Ready' : 'RPC Unconfigured'}
                  </span>
                ) : undefined
              }
            >
              <div className="flex gap-8 mb-16" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="btn btn-outline btn-sm"
                  disabled={blockchainHealthBusy}
                  onClick={() => void runAction(async () => {
                    setBlockchainHealthBusy(true)
                    try {
                      const health = await getBlockchainHealth()
                      setBlockchainHealth(health)
                      showToast({
                        type: health.status === 'healthy' ? 'success' : 'warning',
                        title: 'Sepolia RPC Health',
                        message: health.message,
                      })
                    } finally {
                      setBlockchainHealthBusy(false)
                    }
                  })}
                >
                  {blockchainHealthBusy ? 'Checking Sepolia RPC…' : 'Check Sepolia RPC Health'}
                </button>
                {blockchainStatus && (
                  <span className="text-sm text-dim">
                    Contract:{' '}
                    <span className="mono">
                      {blockchainStatus.contract_configured && blockchainStatus.contract_address
                        ? blockchainStatus.contract_address
                        : 'Not configured'}
                    </span>
                  </span>
                )}
              </div>

              {blockchainHealth && (
                <div className="mb-16">
                  <Alert
                    type={
                      blockchainHealth.status === 'healthy'
                        ? 'success'
                        : blockchainHealth.status === 'not_configured'
                          ? 'info'
                          : 'danger'
                    }
                  >
                    <strong>RPC Health ({blockchainHealth.status}):</strong> {blockchainHealth.message}
                    {blockchainHealth.chain_id_observed != null && (
                      <span>
                        {' '}· Chain ID observed: <span className="mono">{blockchainHealth.chain_id_observed}</span>
                        {blockchainHealth.block_number != null && (
                          <> · Latest Block: <span className="mono">#{blockchainHealth.block_number}</span></>
                        )}
                        {blockchainHealth.latency_ms != null && (
                          <> · Latency: <span className="mono">{blockchainHealth.latency_ms} ms</span></>
                        )}
                      </span>
                    )}
                  </Alert>
                </div>
              )}

              {blockchainStatus && !blockchainStatus.rpc_configured && (
                <div className="mb-16">
                  <Alert type="info">
                    Ethereum Sepolia RPC is not configured yet (<code>ETHEREUM_RPC_URL</code> in <code>backend/.env</code> is empty or still a placeholder). Live on-chain verification is disabled until configured; you can click any Tx Hash link below to inspect it directly on Sepolia Etherscan.
                  </Alert>
                </div>
              )}

              <form
                className="flex gap-8 mb-16"
                style={{ alignItems: 'center', flexWrap: 'wrap' }}
                onSubmit={(e) => {
                  e.preventDefault()
                  const trimmed = customTxHash.trim()
                  if (!/^0x[0-9a-fA-F]{64}$/.test(trimmed)) {
                    setActionBanner({
                      type: 'warning',
                      text: 'Enter a valid 66-character 0x-prefixed Sepolia transaction hash before verifying.',
                    })
                    return
                  }
                  void runAction(async () => {
                    setTxVerifyBusy(true)
                    try {
                      const res = await verifyTransactionHash(trimmed, campaignId)
                      setVerifyOutcome(res)
                      showToast({
                        type: res.verification_status === 'verified' ? 'success' : 'warning',
                        title: 'Sepolia receipt check',
                        message: res.message,
                      })
                      await loadWorkspaceData(campaignId)
                    } finally {
                      setTxVerifyBusy(false)
                    }
                  })
                }}
              >
                <input
                  type="text"
                  aria-label="Sepolia transaction hash"
                  value={customTxHash}
                  onChange={(e) => setCustomTxHash(e.target.value)}
                  placeholder="0x... (paste 66-char Sepolia tx hash to verify receipt)"
                  className="mono"
                  style={{ flex: '1 1 360px', minWidth: 240 }}
                />
                <button
                  type="submit"
                  className="btn btn-primary btn-sm"
                  disabled={txVerifyBusy || Boolean(blockchainStatus && !blockchainStatus.rpc_configured)}
                  title={
                    blockchainStatus && !blockchainStatus.rpc_configured
                      ? 'Set ETHEREUM_RPC_URL in backend/.env to enable live Sepolia RPC receipt verification.'
                      : undefined
                  }
                >
                  {txVerifyBusy ? 'Fetching Receipt…' : 'Verify Tx Hash'}
                </button>
              </form>

              {verifyOutcome && (
                <div className="mb-16" data-testid="sepolia-verify-result">
                  <Alert
                    type={
                      verifyOutcome.verification_status === 'verified'
                        ? 'success'
                        : verifyOutcome.verification_status === 'failed'
                          ? 'danger'
                          : 'warning'
                    }
                  >
                    <strong>Verification Result ({verifyOutcome.verification_status}):</strong> {verifyOutcome.message}
                  </Alert>

                  <div className="kpi-grid mt-12">
                    <div className="glass-inset">
                      <div className="text-sm text-dim">Transaction Hash</div>
                      <div className="mt-4">
                        {(verifyOutcome.tx_hash || verifyOutcome.record?.tx_hash) ? (
                          <HashChip
                            hash={(verifyOutcome.tx_hash || verifyOutcome.record?.tx_hash) as string}
                            href={
                              verifyOutcome.record?.etherscan_url ||
                              `${blockchainStatus?.etherscan_tx_base || 'https://sepolia.etherscan.io/tx/'}${verifyOutcome.tx_hash}`
                            }
                            prefixLength={12}
                            suffixLength={8}
                            status={verifyOutcome.verification_status === 'verified' ? 'verified' : 'pending'}
                          />
                        ) : (
                          <span className="mono">—</span>
                        )}
                      </div>
                    </div>

                    <div className="glass-inset">
                      <div className="text-sm text-dim">Block Number</div>
                      <div className="mono" style={{ fontWeight: 700, marginTop: 4 }}>
                        {(verifyOutcome.block_number ?? verifyOutcome.record?.block_number) != null
                          ? `#${verifyOutcome.block_number ?? verifyOutcome.record?.block_number}`
                          : 'Pending'}
                      </div>
                    </div>

                    <div className="glass-inset">
                      <div className="text-sm text-dim">Receipt Status</div>
                      <div className="mono" style={{ fontWeight: 700, marginTop: 4 }}>
                        {verifyOutcome.receipt_status === 1
                          ? 'Success (1)'
                          : verifyOutcome.receipt_status === 0
                            ? 'Reverted (0)'
                            : 'Not Mined (Pending)'}
                      </div>
                    </div>

                    <div className="glass-inset">
                      <div className="text-sm text-dim">Chain ID &amp; Contract</div>
                      <div className="mono" style={{ fontWeight: 700, marginTop: 4 }}>
                        {verifyOutcome.chain_id_observed ?? '—'} ·{' '}
                        {verifyOutcome.contract_matched === true
                          ? 'Contract Matched'
                          : verifyOutcome.contract_matched === false
                            ? 'Contract Mismatch'
                            : 'Contract N/A'}
                      </div>
                    </div>
                  </div>

                  {verifyOutcome.decoded_event && (
                    <div className="glass-inset mt-12 text-sm">
                      <strong>Decoded DonationStored Event:</strong>{' '}
                      TxID <span className="mono">#{verifyOutcome.decoded_event.transaction_id}</span> ·{' '}
                      Campaign <span>{verifyOutcome.decoded_event.campaign_title}</span> ·{' '}
                      Amount <span className="mono">{formatInr(verifyOutcome.decoded_event.amount_major_units)}</span>{' '}
                      (<span className="mono">{verifyOutcome.decoded_event.amount_subunits}</span> subunits) ·{' '}
                      Donor <span className="mono">{verifyOutcome.decoded_event.donor_address}</span> ·{' '}
                      Flagged{' '}
                      <span className="mono">{verifyOutcome.decoded_event.is_suspicious ? 'Yes' : 'No'}</span>
                    </div>
                  )}

                  {verifyOutcome.mismatch_reasons.length > 0 && (
                    <ul className="mt-12 text-sm" style={{ paddingLeft: 18, margin: '10px 0 0' }}>
                      {verifyOutcome.mismatch_reasons.map((reason, idx) => (
                        <li key={idx}>{reason}</li>
                      ))}
                    </ul>
                  )}

                  <div className="text-sm text-dim mt-8">{verifyOutcome.disclaimer}</div>
                </div>
              )}

              {blockchainRecords.length === 0 && storedDonationHashes.length === 0 ? (
                <EmptyState
                  icon="⛓"
                  title="No blockchain records linked"
                  message="No Ethereum Sepolia transaction hashes have been recorded for this campaign yet."
                />
              ) : (
                <div className="flex-col gap-16">
                  {blockchainRecords.length > 0 && (
                    <div className="table-scroll">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Record</th>
                            <th>Tx Hash</th>
                            <th>Block</th>
                            <th>Verification Result</th>
                            <th>Action</th>
                          </tr>
                        </thead>
                        <tbody>
                          {blockchainRecords.map((rec) => (
                            <tr key={rec.id}>
                              <td className="mono">#{rec.id} (Don #{rec.donation_id ?? '—'})</td>
                              <td>
                                <HashChip
                                  hash={rec.tx_hash}
                                  href={rec.etherscan_url}
                                  prefixLength={10}
                                  suffixLength={6}
                                  status={rec.verification_status === 'verified' ? 'verified' : 'pending'}
                                />
                              </td>
                              <td className="mono">{rec.block_number ?? 'pending'}</td>
                              <td>
                                <span className={`badge ${BADGE_CLASS[rec.verification_status] || 'badge-pending'}`}>
                                  {rec.verification_status}
                                </span>
                              </td>
                              <td>
                                <button
                                  type="button"
                                  className="btn btn-outline btn-sm"
                                  disabled={Boolean(blockchainStatus && !blockchainStatus.rpc_configured)}
                                  title={
                                    blockchainStatus && !blockchainStatus.rpc_configured
                                      ? 'Set ETHEREUM_RPC_URL in backend/.env to enable live Sepolia RPC receipt verification.'
                                      : undefined
                                  }
                                  onClick={() => void runAction(async () => {
                                    const res = await verifyBlockchainRecord(rec.id)
                                    setVerifyOutcome(res)
                                    showToast({
                                      type: res.verification_status === 'verified' ? 'success' : 'warning',
                                      title: 'Chain verification',
                                      message: res.message,
                                    })
                                    await loadWorkspaceData(campaignId)
                                  })}
                                >
                                  Verify Receipt
                                </button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                  {storedDonationHashes.length > 0 && (
                    <div>
                      <div className="text-sm text-dim mb-8" style={{ fontWeight: 600 }}>
                        Stored Donation Tx Hashes (unregistered in audit table)
                      </div>
                      <div className="table-scroll">
                        <table className="data-table">
                          <thead>
                            <tr>
                              <th>Donation</th>
                              <th>Amount</th>
                              <th>Stored Tx Hash</th>
                              <th>Action</th>
                            </tr>
                          </thead>
                          <tbody>
                            {storedDonationHashes.map((d) => (
                              <tr key={`${d.donation_id}-${d.tx_hash}`}>
                                <td className="mono">#{d.donation_id}</td>
                                <td className="mono">
                                  {d.currency === 'USD' ? `$${d.amount.toFixed(2)}` : formatInr(d.amount)}
                                </td>
                                <td>
                                  {d.valid_tx_hash && d.etherscan_url ? (
                                    <HashChip
                                      hash={d.tx_hash}
                                      href={d.etherscan_url}
                                      prefixLength={10}
                                      suffixLength={6}
                                      status="pending"
                                    />
                                  ) : (
                                    <span className="badge badge-danger">Invalid hash: {d.tx_hash}</span>
                                  )}
                                </td>
                                <td>
                                  <button
                                    type="button"
                                    className="btn btn-outline btn-sm"
                                    disabled={
                                      !d.valid_tx_hash ||
                                      Boolean(blockchainStatus && !blockchainStatus.rpc_configured)
                                    }
                                    title={
                                      !d.valid_tx_hash
                                        ? 'Stored hash is not a valid 66-character 0x transaction hash.'
                                        : blockchainStatus && !blockchainStatus.rpc_configured
                                          ? 'Set ETHEREUM_RPC_URL in backend/.env to enable live Sepolia RPC receipt verification.'
                                          : undefined
                                    }
                                    onClick={() => void runAction(async () => {
                                      const res = await verifyTransactionHash(
                                        d.tx_hash,
                                        d.campaign_id,
                                        d.donation_id,
                                      )
                                      setVerifyOutcome(res)
                                      showToast({
                                        type: res.verification_status === 'verified' ? 'success' : 'warning',
                                        title: 'Stored donation receipt check',
                                        message: res.message,
                                      })
                                      await loadWorkspaceData(campaignId)
                                    })}
                                  >
                                    Verify Receipt
                                  </button>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </GlassCard>
          )}
        </>
      )}
    </div>
  )
}
