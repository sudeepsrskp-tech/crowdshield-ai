import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import api from '../api'
import Alert from '../components/Alert'
import {
  AdminArchiveConfirmModal,
  ArchiveCampaignButton,
  PermanentDeleteOrAnonymizeModal,
} from '../components/AdminCampaignArchiveModals'
import {
  anonymizeArchivedCampaign,
  archiveAdminCampaign,
  extractApiError,
  listAdminArchivedCampaigns,
  permanentDeleteArchivedCampaign,
} from '../services/campaignService'
import InvestigationWorkbench from '../components/InvestigationWorkbench'
import CampaignDocumentUploader from '../components/wizard/CampaignDocumentUploader'
import { EmptyState, ErrorState } from '../components/StateView'
import { BlockchainTab, KeystrokeLogsTab, UsersTab } from '../components/admin/AdminLogsAndChainTabs'
import { ConfirmModal } from '../components/ui/ConfirmModal'
import { GlassCard } from '../components/ui/GlassCard'
import { HashChip } from '../components/ui/HashChip'
import { PaginationBar } from '../components/ui/PaginationBar'
import { RiskGauge } from '../components/ui/RiskGauge'
import { SkeletonCard, SkeletonTable } from '../components/ui/Skeleton'
import { StatMetricCard } from '../components/ui/StatMetricCard'
import { useToast } from '../components/ui/ToastProvider'
import { formatInr, formatCampaignAmount, formatDonationAmount } from '../utils/currency'

const TABS = [
  'Overview',
  'Pending Campaigns',
  'All Campaigns',
  'Archived Campaigns',
  'Donations',
  'Payments',
  'Risk Queue',
  'Alerts',
  'Users & Blocks',
  'Keystroke / PoW Logs',
  'Blockchain Panel',
  'AI Investigation',
]
const ETHERSCAN_BASE = 'https://sepolia.etherscan.io/tx/'
const PAGE_SIZE = 8

const REASON_LABELS = {
  UNUSUAL_DONATION_AMOUNT: 'Unusual Amount',
  UNUSUAL_DONATION_FREQUENCY: 'Unusual Frequency',
  ML_ANOMALY_PATTERN: 'ML Pattern',
  REPEATED_PAYMENT_FAILURES: 'Payment Failures',
  RAPID_ACCOUNT_CHANGES: 'Rapid Account Changes',
  RAPID_CAMPAIGN_CHANGES: 'Rapid Campaign Changes',
  VERIFIED_PAYMENT_DISPUTE: 'Verified Dispute',
  ADMIN_REVIEW_FLAGGED: 'Admin Flagged',
}

export default function AdminPanel() {
  const { showToast } = useToast()
  const [tab, setTab] = useState('Overview')
  const [stats, setStats] = useState(null)
  const [loadingStats, setLoadingStats] = useState(true)
  const [statsErr, setStatsErr] = useState('')

  const loadStats = useCallback(() => {
    setLoadingStats(true)
    api.get('/api/admin/stats')
      .then(({ data }) => {
        setStats(data)
        setStatsErr('')
      })
      .catch((err) => setStatsErr(err.response?.data?.error || 'Could not load admin statistics.'))
      .finally(() => setLoadingStats(false))
  }, [])

  useEffect(() => { loadStats() }, [loadStats])

  return (
    <div className="container page-pad">
      <div className="section-head">
        <div>
          <div className="mb-16" style={{ marginBottom: 8 }}>
            <span className="badge badge-violet">Admin Command Center · Human-in-the-Loop</span>
          </div>
          <h2>⚡ Admin Panel</h2>
          <p>Campaign approvals, risk triage with reason codes, INR payment oversight, user blocks, and Sepolia verification.</p>
        </div>
        <Link to="/admin/investigations" className="btn btn-primary btn-sm">🛡 AI Investigation Workspace →</Link>
      </div>

      {statsErr && <ErrorState message={statsErr} onRetry={loadStats} />}

      {loadingStats && !stats ? (
        <div className="grid-3 mb-24">
          <SkeletonCard lines={1} />
          <SkeletonCard lines={1} />
          <SkeletonCard lines={1} />
        </div>
      ) : stats && (
        <div className="grid-3 mb-24">
          <StatMetricCard
            label="Total Transactions"
            value={stats.total_donations}
            numericTarget={stats.total_donations}
            helper={`Avg: ${formatInr(stats.avg_amount, 2)}`}
            tone="cyan"
            icon="◈"
          />
          <StatMetricCard
            label="ML Flagged Signals"
            value={stats.suspicious_count}
            numericTarget={stats.suspicious_count}
            delta={stats.pending_risk_events > 0 ? `${stats.pending_risk_events} pending review` : 'Triage clean'}
            tone={stats.suspicious_count > 0 ? 'pending' : 'verified'}
            icon="⚠"
          />
          <StatMetricCard
            label="Total Volume (INR)"
            value={formatInr(stats.total_amount)}
            numericTarget={Number(stats.total_amount || 0)}
            formatValue={(n) => formatInr(n, 0)}
            helper="Verified & converted INR"
            tone="violet"
            icon="₹"
          />
          <StatMetricCard
            label="On Blockchain"
            value={stats.blockchain_count}
            numericTarget={stats.blockchain_count}
            helper="Anchored to Sepolia ledger"
            tone="verified"
            icon="⛓"
          />
          <StatMetricCard
            label="Pending Campaigns"
            value={stats.pending_campaigns}
            numericTarget={stats.pending_campaigns}
            delta={stats.pending_campaigns > 0 ? 'Needs review' : 'Queue clear'}
            tone={stats.pending_campaigns > 0 ? 'pending' : 'neutral'}
            icon="◷"
          />
          <StatMetricCard
            label="Blocked Logins"
            value={stats.currently_blocked_users}
            numericTarget={stats.currently_blocked_users}
            helper="Active 6-hour lockouts"
            tone={stats.currently_blocked_users > 0 ? 'danger' : 'verified'}
            icon="⛨"
          />
        </div>
      )}

      <div className="tabs" role="tablist" aria-label="Admin sections">
        {TABS.map((t) => (
          <div key={t} role="tab" aria-selected={tab === t} className={`tab ${tab === t ? 'active' : ''}`} onClick={() => setTab(t)}>
            {t}
            {t === 'Archived Campaigns' && stats?.archived_campaigns > 0 ? ` (${stats.archived_campaigns})` : ''}
            {t === 'Payments' && stats?.pending_payments > 0 ? ` (${stats.pending_payments})` : ''}
            {t === 'Alerts' && stats?.unread_alerts > 0 ? ` (${stats.unread_alerts})` : ''}
            {t === 'Risk Queue' && stats?.pending_risk_events > 0 ? ` (${stats.pending_risk_events})` : ''}
          </div>
        ))}
      </div>

      {tab === 'Overview' && stats && <OverviewTab stats={stats} />}
      {tab === 'Pending Campaigns' && <CampaignsReviewTab statusFilter="pending" onChange={loadStats} showToast={showToast} />}
      {tab === 'All Campaigns' && <AllCampaignsTab onChange={loadStats} showToast={showToast} />}
      {tab === 'Archived Campaigns' && <ArchivedCampaignsTab onChange={loadStats} showToast={showToast} />}
      {tab === 'Donations' && <DonationsTab onChange={loadStats} showToast={showToast} />}
      {tab === 'Payments' && <PaymentsTab onChange={loadStats} showToast={showToast} />}
      {tab === 'Risk Queue' && <RiskQueueTab onChange={loadStats} showToast={showToast} />}
      {tab === 'Alerts' && <AlertsTab onChange={loadStats} showToast={showToast} />}
      {tab === 'Users & Blocks' && <UsersTab onChange={loadStats} showToast={showToast} />}
      {tab === 'Keystroke / PoW Logs' && <KeystrokeLogsTab />}
      {tab === 'Blockchain Panel' && <BlockchainTab />}
      {tab === 'AI Investigation' && <InvestigationWorkbench />}
    </div>
  )
}

function OverviewTab({ stats }) {
  const total = Number(stats.total_donations || 0)
  const fraudRatio = total > 0 ? Number(stats.suspicious_count || 0) / total : 0
  const fraudPct = (fraudRatio * 100).toFixed(1)
  const chainPct = total > 0 ? ((Number(stats.blockchain_count || 0) / total) * 100).toFixed(1) : '0.0'
  const gaugeLevel = fraudRatio >= 0.35 ? 'High' : fraudRatio >= 0.15 ? 'Medium' : 'Low'

  return (
    <div className="grid-2">
      <div className="flex-col gap-16">
        <RiskGauge
          score={fraudRatio}
          riskLevel={gaugeLevel}
          label="Flagged Transaction Share"
          note={`${fraudPct}% of transactions triggered screening flags for human review — never treated as automatic proof of fraud.`}
        />
        <GlassCard title="Transaction Benchmarks">
          <div className="flex-between">
            <span className="text-sm text-dim">Average Donation (INR)</span>
            <strong className="mono" style={{ color: 'var(--cyan-2)', fontSize: 17 }}>{formatInr(stats.avg_amount, 2)}</strong>
          </div>
          <div className="flex-between mt-16">
            <span className="text-sm text-dim">Unread Security Alerts</span>
            <span className={`badge ${stats.unread_alerts > 0 ? 'badge-pending' : 'badge-verified'}`}>{stats.unread_alerts || 0}</span>
          </div>
        </GlassCard>
      </div>

      <GlassCard
        title="ML Model & Sepolia Ledger Health"
        badge={
          <span className={`badge ${stats.ml?.model_loaded ? 'badge-verified' : 'badge-pending'}`}>
            {stats.ml?.mode || 'Unknown'}
          </span>
        }
      >
        {stats.ml?.n_estimators && (
          <p className="text-sm text-dim" style={{ marginTop: 0 }}>
            Estimators: <span className="mono">{stats.ml.n_estimators}</span> · Contamination:{' '}
            <span className="mono">{stats.ml.contamination}</span>
          </p>
        )}
        <div className="progress mt-16" style={{ height: 10 }}>
          <div className="progress-fill" style={{ width: `${chainPct}%` }} />
        </div>
        <p className="text-sm text-dim mt-8">{chainPct}% of donations anchored to Ethereum Sepolia ledger.</p>
        <p className="text-sm text-faint mt-16" style={{ marginBottom: 0 }}>
          For network graph analysis, PDF OCR, citation-verified RAG, and LangGraph workflows, launch the{' '}
          <Link to="/admin/investigations" style={{ color: 'var(--cyan-2)', textDecoration: 'underline' }}>AI Investigation Workspace</Link>.
        </p>
      </GlassCard>
    </div>
  )
}

function CampaignsReviewTab({ statusFilter, onChange, showToast }) {
  const [rows, setRows] = useState(null)
  const [rejectingId, setRejectingId] = useState(null)
  const [reason, setReason] = useState('')
  const [archiveTarget, setArchiveTarget] = useState(null)
  const [archiveBusy, setArchiveBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const load = useCallback(() => {
    api.get(`/api/admin/campaigns?status=${statusFilter}`)
      .then(({ data }) => { setRows(data || []); setErr('') })
      .catch((error) => setErr(error.response?.data?.error || 'Could not load pending campaigns.'))
  }, [statusFilter])
  useEffect(() => { load() }, [load])

  const confirmArchive = async () => {
    if (!archiveTarget || archiveBusy) return
    setArchiveBusy(true)
    setErr('')
    setMsg('')
    try {
      const res = await archiveAdminCampaign(archiveTarget.id)
      const text = res.message || 'Campaign archived.'
      setRows((prev) => (prev ? prev.filter((x) => x.id !== archiveTarget.id) : prev))
      setArchiveTarget(null)
      setMsg(text)
      showToast?.({ type: 'success', title: 'Campaign archived', message: text })
      onChange?.()
    } catch (error) {
      const text = extractApiError(error, 'Could not archive campaign.')
      setErr(text)
      showToast?.({ type: 'danger', title: 'Archive failed', message: text })
    } finally {
      setArchiveBusy(false)
    }
  }

  const act = async (id, action, payload = {}) => {
    setErr('')
    setMsg('')
    try {
      const { data } = await api.post(`/api/admin/campaigns/${id}/${action}`, payload)
      setMsg(data.message)
      showToast?.({ type: action === 'approve' ? 'success' : 'warning', title: `Campaign ${action}ed`, message: data.message })
      setRejectingId(null)
      setReason('')
      load()
      onChange?.()
    } catch (error) {
      setErr(error.response?.data?.error || `Could not ${action} campaign.`)
    }
  }

  if (err && !rows) return <ErrorState message={err} onRetry={load} />
  if (!rows) return <SkeletonTable rows={3} columns={5} />
  const activePending = rows.filter((c) => c.is_active !== false && c.is_active !== 0)
  if (activePending.length === 0) return <EmptyState icon="✅" title="All caught up" message="No pending campaigns waiting for review." />

  return (
    <div className="flex-col gap-16">
      {msg && <Alert type="success">{msg}</Alert>}
      {err && <Alert type="danger">{err}</Alert>}
      <div className="glass-card table-scroll">
        <table className="data-table">
          <thead><tr><th>Campaign</th><th>Creator</th><th>Goal</th><th>Submitted</th><th>Actions</th></tr></thead>
          <tbody>
            {activePending.map((c) => (
              <tr key={c.id}>
                <td style={{ maxWidth: 360 }}>
                  <div style={{ fontWeight: 600, color: 'var(--ink)' }}>{c.title}</div>
                  <div className="text-sm text-dim mt-8" style={{ whiteSpace: 'pre-line' }}>{c.description}</div>
                </td>
                <td>{c.creator_name}</td>
                <td className="mono">{formatCampaignAmount(c, 'goal')}</td>
                <td className="text-sm text-dim">{new Date(c.created_at).toLocaleDateString()}</td>
                <td>
                  <div className="flex gap-8" style={{ flexWrap: 'wrap' }}>
                    <Link to={`/campaigns/${c.id}`} className="btn btn-outline btn-sm">Preview</Link>
                    <button type="button" className="btn btn-verified btn-sm" onClick={() => act(c.id, 'approve')}>Approve</button>
                    {rejectingId === c.id ? (
                      <div className="flex gap-8" style={{ alignItems: 'center' }}>
                        <input
                          style={{ width: 160, padding: '5px 8px', fontSize: 12.5, border: '1px solid var(--line-strong)', borderRadius: 6, background: 'var(--surface-2)', color: 'var(--ink)' }}
                          value={reason}
                          onChange={(e) => setReason(e.target.value)}
                          placeholder="Reason (optional)"
                        />
                        <button type="button" className="btn btn-danger btn-sm" onClick={() => act(c.id, 'reject', { reason })}>Confirm</button>
                        <button type="button" className="btn btn-outline btn-sm" onClick={() => { setRejectingId(null); setReason('') }}>Cancel</button>
                      </div>
                    ) : (
                      <button type="button" className="btn btn-danger btn-sm" onClick={() => setRejectingId(c.id)}>Reject</button>
                    )}
                    <ArchiveCampaignButton
                      campaign={c}
                      disabled={archiveBusy && archiveTarget?.id === c.id}
                      onArchive={(target) => {
                        setMsg('')
                        setErr('')
                        setArchiveTarget(target)
                      }}
                    />
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <AdminArchiveConfirmModal
        campaign={archiveTarget}
        busy={archiveBusy}
        onConfirm={() => void confirmArchive()}
        onCancel={() => {
          if (!archiveBusy) setArchiveTarget(null)
        }}
      />
    </div>
  )
}

function AllCampaignsTab({ onChange, showToast }) {
  const [rows, setRows] = useState(null)
  const [page, setPage] = useState(1)
  const [archiveTarget, setArchiveTarget] = useState(null)
  const [archiveBusy, setArchiveBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const load = useCallback(() => {
    api.get('/api/admin/campaigns')
      .then(({ data }) => { setRows(data || []); setErr('') })
      .catch((e) => setErr(e.response?.data?.error || 'Could not load campaigns.'))
  }, [])
  useEffect(() => { load() }, [load])

  const confirmArchive = async () => {
    if (!archiveTarget || archiveBusy) return
    setArchiveBusy(true)
    setErr('')
    setMsg('')
    try {
      const res = await archiveAdminCampaign(archiveTarget.id)
      const text = res.message || 'Campaign archived.'
      setRows((prev) => (prev ? prev.filter((x) => x.id !== archiveTarget.id) : prev))
      setArchiveTarget(null)
      setMsg(text)
      showToast?.({ type: 'success', title: 'Campaign archived', message: text })
      onChange?.()
    } catch (e) {
      const text = extractApiError(e, 'Could not archive campaign.')
      setErr(text)
      showToast?.({ type: 'danger', title: 'Archive failed', message: text })
    } finally {
      setArchiveBusy(false)
    }
  }

  if (err && !rows) return <ErrorState message={err} onRetry={load} />
  if (!rows) return <SkeletonTable rows={4} columns={7} />

  const badgeMap = { pending: 'badge-pending', approved: 'badge-verified', rejected: 'badge-danger' }
  const activeRows = rows.filter((c) => c.is_active !== false && c.is_active !== 0)
  const visible = activeRows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)

  return (
    <div className="flex-col gap-16">
      {msg && <Alert type="success">{msg}</Alert>}
      {err && <Alert type="danger">{err}</Alert>}
      <div className="glass-card table-scroll">
        <table className="data-table">
          <thead><tr><th>Title</th><th>Creator</th><th>Goal</th><th>Raised</th><th>Status</th><th>Active</th><th>Actions</th></tr></thead>
          <tbody>
            {visible.map((c) => (
              <tr key={c.id}>
                <td style={{ fontWeight: 600, color: 'var(--ink)' }}>{c.title}</td>
                <td>{c.creator_name}</td>
                <td className="mono">{formatCampaignAmount(c, 'goal')}</td>
                <td className="mono" style={{ color: 'var(--cyan-2)' }}>{formatCampaignAmount(c, 'current')}</td>
                <td><span className={`badge ${badgeMap[c.status]}`}>{c.status}</span></td>
                <td><span className="badge badge-verified">Active</span></td>
                <td>
                  <div className="flex gap-8" style={{ flexWrap: 'wrap', alignItems: 'center' }}>
                    <Link to={`/campaigns/${c.id}`} className="btn btn-outline btn-sm">View</Link>
                    <ArchiveCampaignButton
                      campaign={c}
                      disabled={archiveBusy && archiveTarget?.id === c.id}
                      onArchive={(target) => {
                        setMsg('')
                        setErr('')
                        setArchiveTarget(target)
                      }}
                    />
                  </div>
                </td>
              </tr>
            ))}
            {visible.length === 0 && (
              <tr>
                <td colSpan={7} className="text-center text-faint" style={{ padding: 24 }}>
                  No active campaigns. Archived campaigns can be reviewed in the Archived Campaigns tab.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <PaginationBar page={page} pageSize={PAGE_SIZE} totalItems={activeRows.length} onPageChange={setPage} />
      <AdminArchiveConfirmModal
        campaign={archiveTarget}
        busy={archiveBusy}
        onConfirm={() => void confirmArchive()}
        onCancel={() => {
          if (!archiveBusy) setArchiveTarget(null)
        }}
      />
    </div>
  )
}

function ArchivedCampaignsTab({ onChange, showToast }) {
  const [rows, setRows] = useState(null)
  const [page, setPage] = useState(1)
  const [docsCampaign, setDocsCampaign] = useState(null)
  const [modalTarget, setModalTarget] = useState(null)
  const [modalMode, setModalMode] = useState('permanent-delete')
  const [modalBusy, setModalBusy] = useState(false)
  const [blockedNotice, setBlockedNotice] = useState(null)
  const [fallbackAnonymize, setFallbackAnonymize] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const load = useCallback(() => {
    listAdminArchivedCampaigns()
      .then((data) => { setRows(data || []); setErr('') })
      .catch((e) => setErr(extractApiError(e, 'Could not load archived campaigns.')))
  }, [])
  useEffect(() => { load() }, [load])

  const openModal = (campaign, mode) => {
    setErr('')
    setMsg('')
    setBlockedNotice(null)
    setFallbackAnonymize(false)
    setModalMode(mode)
    setModalTarget(campaign)
  }

  const handleConfirmPermanentDelete = async (confirmTitle) => {
    if (!modalTarget || modalBusy) return
    setModalBusy(true)
    setErr('')
    try {
      const res = await permanentDeleteArchivedCampaign(modalTarget.id, confirmTitle)
      const text = res.message || `Archived campaign #${modalTarget.id} was permanently deleted.`
      if (docsCampaign?.id === modalTarget.id) setDocsCampaign(null)
      setModalTarget(null)
      setBlockedNotice(null)
      setFallbackAnonymize(false)
      setMsg(text)
      showToast?.({ type: 'success', title: 'Permanently deleted', message: text })
      load()
      onChange?.()
    } catch (e) {
      const payload = e?.response?.data || {}
      const text = extractApiError(e, 'Could not permanently delete archived campaign.')
      if (e?.response?.status === 409 && payload.can_anonymize) {
        setBlockedNotice(text)
        setFallbackAnonymize(true)
        setModalMode('anonymize')
      } else {
        setBlockedNotice(text)
        setErr(text)
      }
      showToast?.({ type: 'danger', title: 'Deletion blocked', message: text })
    } finally {
      setModalBusy(false)
    }
  }

  const handleConfirmAnonymize = async (confirmTitle) => {
    if (!modalTarget || modalBusy) return
    setModalBusy(true)
    setErr('')
    try {
      const res = await anonymizeArchivedCampaign(modalTarget.id, confirmTitle)
      const text = res.message || 'Personal details anonymized while retaining protected records.'
      setModalTarget(null)
      setBlockedNotice(null)
      setFallbackAnonymize(false)
      setMsg(text)
      showToast?.({ type: 'success', title: 'Campaign anonymized', message: text })
      load()
      onChange?.()
    } catch (e) {
      const text = extractApiError(e, 'Could not anonymize archived campaign.')
      setErr(text)
      showToast?.({ type: 'danger', title: 'Anonymization failed', message: text })
    } finally {
      setModalBusy(false)
    }
  }

  if (err && !rows) return <ErrorState message={err} onRetry={load} />
  if (!rows) return <SkeletonTable rows={3} columns={6} />
  if (rows.length === 0) {
    return (
      <EmptyState
        icon="📦"
        title="No archived campaigns"
        message="Archived campaigns appear here with full financial, document, and blockchain history intact."
      />
    )
  }

  const badgeMap = { pending: 'badge-pending', approved: 'badge-verified', rejected: 'badge-danger' }
  const visible = rows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)

  return (
    <div className="flex-col gap-16">
      {msg && <Alert type="success">{msg}</Alert>}
      {err && <Alert type="danger">{err}</Alert>}
      <div className="glass-card table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Campaign Title</th>
              <th>Creator</th>
              <th>Archived Date</th>
              <th>Status &amp; Retained Records</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((c) => {
              const totalDonations = Number(c.total_donation_count ?? c.donation_count ?? 0)
              const paymentCount = Number(c.payment_count ?? 0)
              const refundCount = Number(c.refund_count ?? 0)
              const disputeCount = Number(c.dispute_count ?? 0)
              const docCount = Number(c.document_count ?? 0)
              const chainCount = Number(c.blockchain_count ?? 0)
              const isAnonymized = Boolean(c.anonymized_at || c.is_anonymized)
              const archivedDate = c.archived_at
                ? new Date(c.archived_at).toLocaleString()
                : (c.updated_at
                  ? new Date(c.updated_at).toLocaleString()
                  : (c.created_at ? new Date(c.created_at).toLocaleString() : 'Archived'))

              return (
                <tr key={c.id}>
                  <td className="mono">#{c.id}</td>
                  <td style={{ fontWeight: 600, color: 'var(--ink)' }}>
                    <div>{c.title}</div>
                    {isAnonymized && <span className="badge badge-neutral mt-8">Anonymized</span>}
                  </td>
                  <td>{c.creator_name || 'Creator anonymized'}</td>
                  <td className="text-sm text-dim">{archivedDate}</td>
                  <td>
                    <div className="flex-col gap-8">
                      <div>
                        <span className="badge badge-neutral">Archived</span>
                        <span className={`badge ${badgeMap[c.status] || 'badge-neutral'}`} style={{ marginLeft: 6 }}>{c.status}</span>
                      </div>
                      <div className="text-sm text-dim mono">
                        {totalDonations} don · {paymentCount} pay · {refundCount} ref · {disputeCount} disp · {docCount} docs · {chainCount} chain
                      </div>
                    </div>
                  </td>
                  <td>
                    <div className="flex gap-8" style={{ flexWrap: 'wrap', alignItems: 'center' }}>
                      <Link to={`/campaigns/${c.id}`} className="btn btn-outline btn-sm">View</Link>
                      <button
                        type="button"
                        className="btn btn-outline btn-sm"
                        aria-label={`Supporting documents for ${c.title}`}
                        onClick={() => setDocsCampaign((prev) => (prev?.id === c.id ? null : c))}
                      >
                        Docs
                      </button>
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        aria-label={`Delete permanently ${c.title}`}
                        onClick={() => openModal(c, 'permanent-delete')}
                      >
                        Delete Permanently
                      </button>
                    </div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <PaginationBar page={page} pageSize={PAGE_SIZE} totalItems={rows.length} onPageChange={setPage} />
      {docsCampaign && (
        <div className="flex-col gap-8">
          <div className="flex-between">
            <strong className="text-sm">Supporting Documents for Archived Campaign #{docsCampaign.id}</strong>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setDocsCampaign(null)}>
              Close Docs Panel
            </button>
          </div>
          <CampaignDocumentUploader
            campaignId={docsCampaign.id}
            campaignTitle={docsCampaign.title}
            isAdmin
          />
        </div>
      )}
      <PermanentDeleteOrAnonymizeModal
        campaign={modalTarget}
        mode={modalMode}
        busy={modalBusy}
        blockedNotice={blockedNotice}
        canFallbackAnonymize={fallbackAnonymize}
        onConfirmPermanentDelete={(title) => void handleConfirmPermanentDelete(title)}
        onConfirmAnonymize={(title) => void handleConfirmAnonymize(title)}
        onClose={() => {
          if (!modalBusy) {
            setModalTarget(null)
            setBlockedNotice(null)
            setFallbackAnonymize(false)
          }
        }}
      />
    </div>
  )
}

function DonationsTab({ onChange, showToast }) {
  const [showSuspicious, setShowSuspicious] = useState(false)
  const [rows, setRows] = useState(null)
  const [page, setPage] = useState(1)
  const [refundTarget, setRefundTarget] = useState(null)
  const [refundBusy, setRefundBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const load = useCallback(() => {
    api.get(`/api/admin/donations${showSuspicious ? '?suspicious=true' : ''}`)
      .then(({ data }) => { setRows(data || []); setErr('') })
      .catch((e) => setErr(e.response?.data?.error || 'Could not load donations.'))
  }, [showSuspicious])

  useEffect(() => { setPage(1); load() }, [load])

  const review = async (id, action) => {
    setMsg('')
    setErr('')
    try {
      const { data } = await api.post(`/api/admin/donations/${id}/review`, { action })
      setMsg(data.message)
      showToast?.({ type: 'success', title: 'Review updated', message: data.message })
      load()
      onChange?.()
    } catch (e) {
      setErr(e.response?.data?.error || 'Could not update donation review.')
    }
  }

  const confirmRefundDonation = async () => {
    if (!refundTarget) return
    setRefundBusy(true)
    setMsg('')
    setErr('')
    try {
      await api.post(`/api/admin/donations/${refundTarget.id}/refund`, { reason: 'Refunded by administrator' })
      const text = `Donation #${refundTarget.id} refunded and deducted from campaign balance.`
      setMsg(text)
      showToast?.({ type: 'warning', title: 'Donation refunded', message: text })
      setRefundTarget(null)
      load()
      onChange?.()
    } catch (e) {
      setErr(e.response?.data?.error || 'Could not refund donation.')
      setRefundTarget(null)
    } finally {
      setRefundBusy(false)
    }
  }

  if (err && !rows) return <ErrorState message={err} onRetry={load} />
  if (!rows) return <SkeletonTable rows={4} columns={8} />

  const visible = rows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)

  return (
    <div className="flex-col gap-16">
      {msg && <Alert type="success">{msg}</Alert>}
      {err && <Alert type="danger">{err}</Alert>}
      <div className="flex gap-8">
        <button type="button" className={`btn btn-sm ${!showSuspicious ? 'btn-primary' : 'btn-outline'}`} onClick={() => setShowSuspicious(false)}>All Donations</button>
        <button type="button" className={`btn btn-sm ${showSuspicious ? 'btn-primary' : 'btn-outline'}`} onClick={() => setShowSuspicious(true)}>ML-Flagged Only</button>
      </div>
      <div className="glass-card table-scroll">
        <table className="data-table">
          <thead><tr><th>Donor</th><th>Campaign</th><th>Amount</th><th>Method</th><th>Payment</th><th>ML Score</th><th>Risk Level</th><th>Reason Codes</th><th>Status</th><th>Date</th><th>Chain</th><th>Review</th></tr></thead>
          <tbody>
            {visible.map((d) => {
              const risk = d.risk_level || (d.is_suspicious ? 'Medium' : 'Low')
              const riskCls = risk === 'High' ? 'badge-danger' : risk === 'Medium' ? 'badge-pending' : 'badge-verified'
              const reasons = d.reason_codes || []
              const pStatus = d.payment_status || 'paid'
              return (
                <tr key={d.id}>
                  <td>{d.donor_name}</td>
                  <td>{d.campaign_title}</td>
                  <td className="mono">{formatDonationAmount(d, null)}</td>
                  <td className="text-sm">{String(d.payment_method || 'legacy').toUpperCase()}</td>
                  <td>
                    {pStatus === 'refunded'
                      ? <span className="badge badge-neutral">Refunded</span>
                      : <span className="badge badge-verified">Paid</span>}
                  </td>
                  <td className="mono text-sm">{d.anomaly_score?.toFixed?.(3) ?? '—'}</td>
                  <td><span className={`badge ${riskCls}`}>{risk}</span></td>
                  <td>
                    {reasons.length > 0 ? (
                      <div className="flex gap-8" style={{ flexWrap: 'wrap' }}>
                        {reasons.map((c) => (
                          <span key={c} className="badge badge-neutral">{REASON_LABELS[c] || c}</span>
                        ))}
                      </div>
                    ) : <span className="text-faint text-sm">—</span>}
                  </td>
                  <td>
                    {d.review_status === 'cleared'
                      ? <span className="badge badge-verified">Cleared</span>
                      : d.is_suspicious
                        ? <span className="badge badge-pending">Pending Review</span>
                        : <span className="badge badge-verified">Normal</span>}
                  </td>
                  <td className="text-sm text-dim">{new Date(d.donated_at).toLocaleDateString()}</td>
                  <td>
                    <HashChip
                      hash={d.tx_hash || ''}
                      href={d.tx_hash ? `${ETHERSCAN_BASE}${d.tx_hash}` : undefined}
                      prefixLength={8}
                      suffixLength={4}
                    />
                  </td>
                  <td>
                    <div className="flex gap-8">
                      {d.is_suspicious ? (
                        <button type="button" className="btn btn-verified btn-sm" onClick={() => review(d.id, 'clear')}>Clear Flag</button>
                      ) : (
                        <button type="button" className="btn btn-outline btn-sm" onClick={() => review(d.id, 'flag')}>Flag</button>
                      )}
                      {pStatus === 'paid' && (
                        <button type="button" className="btn btn-danger btn-sm" onClick={() => setRefundTarget(d)}>Refund</button>
                      )}
                    </div>
                  </td>
                </tr>
              )
            })}
            {rows.length === 0 && (
              <tr><td colSpan={12} className="text-center text-faint" style={{ padding: 24 }}>No matching donations found.</td></tr>
            )}
          </tbody>
        </table>
      </div>

      <PaginationBar page={page} pageSize={PAGE_SIZE} totalItems={rows.length} onPageChange={setPage} />

      <ConfirmModal
        open={Boolean(refundTarget)}
        title="Confirm Donation Refund"
        message={`Refund donation #${refundTarget?.id || ''} (${refundTarget ? formatDonationAmount(refundTarget, null) : ''}) and deduct it from "${refundTarget?.campaign_title || ''}"?`}
        confirmLabel="Refund Donation"
        tone="danger"
        busy={refundBusy}
        onConfirm={confirmRefundDonation}
        onCancel={() => setRefundTarget(null)}
      />
    </div>
  )
}

function PaymentsTab({ onChange, showToast }) {
  const [statusFilter, setStatusFilter] = useState('')
  const [rows, setRows] = useState(null)
  const [page, setPage] = useState(1)
  const [refundTarget, setRefundTarget] = useState(null)
  const [refundBusy, setRefundBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const load = useCallback(() => {
    api.get(`/api/admin/payments${statusFilter ? `?status=${statusFilter}` : ''}`)
      .then(({ data }) => { setRows(data || []); setErr('') })
      .catch((e) => setErr(e.response?.data?.error || 'Could not load payments.'))
  }, [statusFilter])

  useEffect(() => { setPage(1); load() }, [load])

  const confirmRefundPayment = async () => {
    if (!refundTarget) return
    setRefundBusy(true)
    setMsg('')
    setErr('')
    try {
      const { data } = await api.post(`/api/admin/payments/${refundTarget.id}/refund`, { reason: 'Admin initiated refund' })
      const text = `Payment #${refundTarget.id} refunded${data.refund_id ? ` (${data.refund_id})` : ''}.`
      setMsg(text)
      showToast?.({ type: 'warning', title: 'Payment refunded', message: text })
      setRefundTarget(null)
      load()
      onChange?.()
    } catch (e) {
      setErr(e.response?.data?.error || 'Could not process refund.')
      setRefundTarget(null)
    } finally {
      setRefundBusy(false)
    }
  }

  const badgeFor = (st) => {
    if (st === 'paid') return <span className="badge badge-verified">Paid</span>
    if (st === 'pending') return <span className="badge badge-pending">Pending</span>
    if (st === 'failed') return <span className="badge badge-danger">Failed</span>
    return <span className="badge badge-neutral">{st}</span>
  }

  if (err && !rows) return <ErrorState message={err} onRetry={load} />
  if (!rows) return <SkeletonTable rows={4} columns={7} />

  const visible = rows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)

  return (
    <div className="flex-col gap-16">
      {msg && <Alert type="success">{msg}</Alert>}
      {err && <Alert type="danger">{err}</Alert>}
      <div className="flex gap-8" style={{ flexWrap: 'wrap' }}>
        {['', 'pending', 'paid', 'failed', 'cancelled', 'refunded'].map((st) => (
          <button
            key={st || 'all'}
            type="button"
            className={`btn btn-sm ${statusFilter === st ? 'btn-primary' : 'btn-outline'}`}
            onClick={() => setStatusFilter(st)}
          >
            {st ? st.charAt(0).toUpperCase() + st.slice(1) : 'All'}
          </button>
        ))}
      </div>
      <div className="glass-card table-scroll">
        <table className="data-table">
          <thead><tr><th>Donor</th><th>Campaign</th><th>Amount</th><th>Method</th><th>Status</th><th>Order / Payment ID</th><th>Notes</th><th>Date</th><th>Action</th></tr></thead>
          <tbody>
            {visible.map((p) => (
              <tr key={p.id}>
                <td>{p.donor_name}</td>
                <td>{p.campaign_title}</td>
                <td className="mono">{formatDonationAmount(p, null)}</td>
                <td className="text-sm">{String(p.payment_method || 'upi').toUpperCase()}</td>
                <td>{badgeFor(p.status)}</td>
                <td className="mono text-sm">
                  <div>{p.provider_order_id || '—'}</div>
                  {p.provider_payment_id && <div className="text-faint">{p.provider_payment_id}</div>}
                </td>
                <td className="text-sm text-dim">{p.failure_reason || '—'}</td>
                <td className="text-sm text-dim">{new Date(p.created_at).toLocaleDateString()}</td>
                <td>
                  {p.status === 'paid' && (
                    <button type="button" className="btn btn-danger btn-sm" onClick={() => setRefundTarget(p)}>Refund</button>
                  )}
                </td>
              </tr>
            ))}
            {rows.length === 0 && (
              <tr><td colSpan={9} className="text-center text-faint" style={{ padding: 24 }}>No payment transactions match this filter.</td></tr>
            )}
          </tbody>
        </table>
      </div>

      <PaginationBar page={page} pageSize={PAGE_SIZE} totalItems={rows.length} onPageChange={setPage} />

      <ConfirmModal
        open={Boolean(refundTarget)}
        title="Confirm Payment Refund"
        message={`Issue an administrator refund for payment #${refundTarget?.id || ''} (${refundTarget?.provider_order_id || ''})?`}
        confirmLabel="Confirm Refund"
        tone="danger"
        busy={refundBusy}
        onConfirm={confirmRefundPayment}
        onCancel={() => setRefundTarget(null)}
      />
    </div>
  )
}

function RiskQueueTab({ onChange, showToast }) {
  const [rows, setRows] = useState(null)
  const [pendingOnly, setPendingOnly] = useState(false)
  const [page, setPage] = useState(1)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const load = useCallback(() => {
    api.get(`/api/admin/risk-events${pendingOnly ? '?status=pending_review' : ''}`)
      .then(({ data }) => { setRows(data || []); setErr('') })
      .catch((e) => setErr(e.response?.data?.error || 'Could not load fraud risk events.'))
  }, [pendingOnly])

  useEffect(() => { setPage(1); load() }, [load])

  const reviewEvent = async (id, action) => {
    setMsg('')
    setErr('')
    try {
      const { data } = await api.post(`/api/admin/risk-events/${id}/review`, { action })
      setMsg(data.message)
      showToast?.({ type: 'success', title: `Risk event ${action}`, message: data.message })
      load()
      onChange?.()
    } catch (e) {
      setErr(e.response?.data?.error || 'Could not update risk review.')
    }
  }

  if (err && !rows) return <ErrorState message={err} onRetry={load} />
  if (!rows) return <SkeletonTable rows={4} columns={7} />

  const visible = rows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)

  return (
    <div className="flex-col gap-16">
      {msg && <Alert type="success">{msg}</Alert>}
      {err && <Alert type="danger">{err}</Alert>}
      <div className="flex-between" style={{ gap: 12, flexWrap: 'wrap' }}>
        <p className="text-sm text-dim" style={{ margin: 0 }}>
          Risk events record behavioral reason codes and timestamps for human review without treating automated scores as proof of fraud.
        </p>
        <div className="flex gap-8">
          <button type="button" className={`btn btn-sm ${!pendingOnly ? 'btn-primary' : 'btn-outline'}`} onClick={() => setPendingOnly(false)}>All Events</button>
          <button type="button" className={`btn btn-sm ${pendingOnly ? 'btn-primary' : 'btn-outline'}`} onClick={() => setPendingOnly(true)}>Pending Review</button>
        </div>
      </div>
      <div className="glass-card table-scroll">
        <table className="data-table">
          <thead><tr><th>Time</th><th>Entity</th><th>Account</th><th>Risk</th><th>Reason Codes</th><th>Status</th><th>Review</th></tr></thead>
          <tbody>
            {visible.map((r) => {
              const riskCls = r.risk_level === 'High' ? 'badge-danger' : r.risk_level === 'Medium' ? 'badge-pending' : 'badge-verified'
              return (
                <tr key={r.id}>
                  <td className="text-sm text-dim">{new Date(r.created_at).toLocaleString()}</td>
                  <td><span className="badge badge-neutral">{r.entity_type} #{r.entity_id}</span></td>
                  <td>{r.username || (r.user_id ? `User #${r.user_id}` : '—')}</td>
                  <td><span className={`badge ${riskCls}`}>{r.risk_level}</span></td>
                  <td>
                    <div className="flex gap-8" style={{ flexWrap: 'wrap' }}>
                      {(r.reason_codes || []).map((c) => (
                        <span key={c} className="badge badge-neutral">{REASON_LABELS[c] || c}</span>
                      ))}
                    </div>
                  </td>
                  <td>
                    {r.review_status === 'cleared'
                      ? <span className="badge badge-verified">Cleared</span>
                      : r.review_status === 'confirmed'
                        ? <span className="badge badge-danger">Confirmed</span>
                        : <span className="badge badge-pending">Pending Review</span>}
                  </td>
                  <td>
                    <div className="flex gap-8">
                      {r.review_status !== 'cleared' && (
                        <button type="button" className="btn btn-verified btn-sm" onClick={() => reviewEvent(r.id, 'clear')}>Clear</button>
                      )}
                      {r.review_status !== 'confirmed' && (
                        <button type="button" className="btn btn-outline btn-sm" onClick={() => reviewEvent(r.id, 'confirm')}>Confirm</button>
                      )}
                    </div>
                  </td>
                </tr>
              )
            })}
            {rows.length === 0 && (
              <tr><td colSpan={7} className="text-center text-faint" style={{ padding: 24 }}>No matching risk events found.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      <PaginationBar page={page} pageSize={PAGE_SIZE} totalItems={rows.length} onPageChange={setPage} />
    </div>
  )
}

function AlertsTab({ onChange, showToast }) {
  const [rows, setRows] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  const load = useCallback(() => {
    api.get('/api/notifications')
      .then(({ data }) => { setRows(data || []); setErr('') })
      .catch((e) => setErr(e.response?.data?.error || 'Could not load alerts.'))
  }, [])
  useEffect(() => { load() }, [load])

  const markRead = async (id) => {
    await api.post(`/api/notifications/${id}/read`)
    load()
    onChange?.()
  }

  const markAllRead = async () => {
    setBusy(true)
    try {
      await api.post('/api/notifications/read-all')
      showToast?.({ type: 'info', title: 'Alerts acknowledged', message: 'All admin alerts marked as read.' })
      load()
      onChange?.()
    } finally {
      setBusy(false)
    }
  }

  if (err) return <ErrorState message={err} onRetry={load} />
  if (!rows) return <SkeletonTable rows={3} columns={3} />
  if (rows.length === 0) {
    return <EmptyState icon="🔔" title="No security alerts" message="No security or fraud alerts recorded yet." />
  }
  const hasUnread = rows.some((n) => !n.is_read)

  return (
    <div>
      {hasUnread && (
        <div className="flex-between mb-16">
          <span className="text-sm text-dim">Click any unread alert to mark it acknowledged.</span>
          <button type="button" className="btn btn-outline btn-sm" disabled={busy} onClick={markAllRead}>
            {busy ? 'Marking…' : 'Mark all as read'}
          </button>
        </div>
      )}
      {rows.map((n) => (
        <div
          key={n.id}
          role={n.is_read ? undefined : 'button'}
          tabIndex={n.is_read ? undefined : 0}
          className={`notif-card ${n.type}`}
          onClick={() => !n.is_read && markRead(n.id)}
          onKeyDown={(e) => {
            if (!n.is_read && (e.key === 'Enter' || e.key === ' ')) {
              e.preventDefault()
              markRead(n.id)
            }
          }}
          style={{ cursor: n.is_read ? 'default' : 'pointer', opacity: n.is_read ? 0.8 : 1 }}
        >
          <div style={{ flex: 1 }}>
            <div className="notif-title">{!n.is_read && '● '}{n.title}</div>
            <div className="notif-msg">{n.message}</div>
            <div className="notif-time">{new Date(n.created_at).toLocaleString()}</div>
          </div>
        </div>
      ))}
    </div>
  )
}
