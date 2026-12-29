import { useCallback, useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import api from '../api'
import { useAuth } from '../context/AuthContext'
import { useKeystroke } from '../hooks/useKeystroke'
import Alert from '../components/Alert'
import { PermanentDeleteOrAnonymizeModal } from '../components/AdminCampaignArchiveModals'
import { CampaignDeleteButton, CampaignDeleteModal } from '../components/CampaignDeleteControl'
import PasswordField from '../components/PasswordField'
import { EmptyState, ErrorState } from '../components/StateView'
import { DonationReceiptModal } from '../components/dashboard/DonationReceiptModal'
import CampaignDocumentUploader from '../components/wizard/CampaignDocumentUploader'
import { useCampaignDelete } from '../hooks/useCampaignDelete'
import {
  anonymizeArchivedCampaign,
  extractApiError,
  permanentDeleteArchivedCampaign,
} from '../services/campaignService'
import {
  ConfirmModal,
  DashboardSidebar,
  GlassCard,
  HashChip,
  PaginationBar,
  SkeletonCard,
  SkeletonTable,
  StatMetricCard,
  TrendChart,
  useToast,
} from '../components/ui'
import { formatInr, formatCampaignAmount, formatDonationAmount, toInr } from '../utils/currency'

const TABS = ['Overview', 'My Campaigns', 'My Donations', 'Notifications', 'Profile', 'Password']
const SIDEBAR_ICONS = {
  Overview: '◈',
  'My Campaigns': '↗',
  'My Donations': '✓',
  Notifications: '◎',
  Profile: '○',
  Password: '⛨',
}
const ETHERSCAN_BASE = 'https://sepolia.etherscan.io/tx/'
const PAGE_SIZE = 6

export default function Dashboard() {
  const { user, refreshUser } = useAuth()
  const { showToast } = useToast()
  const location = useLocation()
  const queryTab = new URLSearchParams(location.search).get('tab')
  const requestedTab = TABS.includes(queryTab)
    ? queryTab
    : (TABS.includes(location.state?.tab) ? location.state.tab : 'Overview')

  const [tab, setTab] = useState(requestedTab)
  const [campaigns, setCampaigns] = useState([])
  const [donations, setDonations] = useState([])
  const [payments, setPayments] = useState([])
  const [isSandbox, setIsSandbox] = useState(false)
  const [notifications, setNotifications] = useState([])
  const [stats, setStats] = useState([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [justSubmitted, setJustSubmitted] = useState(Boolean(location.state?.justSubmitted))
  const [createdCampaignForDocs, setCreatedCampaignForDocs] = useState(() => location.state?.createdCampaign || null)

  const loadAll = useCallback(async () => {
    setLoading(true)
    try {
      setLoadError('')
      const [cRes, dRes, pRes, cfgRes, nRes, sRes] = await Promise.all([
        api.get('/api/campaigns/mine'),
        api.get('/api/donations/mine'),
        api.get('/api/payments/mine').catch(() => ({ data: [] })),
        api.get('/api/payments/config').catch(() => ({ data: {} })),
        api.get('/api/notifications'),
        api.get('/api/stats'),
      ])
      setCampaigns(cRes.data || [])
      setDonations(dRes.data || [])
      setPayments(pRes.data || [])
      setIsSandbox(Boolean(cfgRes.data?.sandbox))
      setNotifications(nRes.data || [])
      setStats(sRes.data || [])
    } catch (err) {
      setLoadError(err.response?.data?.error || 'Could not load dashboard data.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (TABS.includes(queryTab)) setTab(queryTab)
  }, [queryTab])

  useEffect(() => {
    loadAll()
  }, [loadAll])

  const totalDonated = donations
    .filter((d) => d.payment_status !== 'refunded')
    .reduce((s, d) => s + Number(d.amount_inr ?? toInr(d.amount, d.currency)), 0)
  const totalRaised = campaigns.reduce(
    (s, c) => s + Number(c.current_amount_inr ?? toInr(c.current_amount, c.currency)),
    0,
  )
  const approvedCount = campaigns.filter((c) => c.status === 'approved').length
  const unreadCount = notifications.filter((n) => !n.is_read).length

  const sidebarItems = TABS.map((name) => ({
    id: name,
    label: name,
    icon: SIDEBAR_ICONS[name],
    badge: name === 'Notifications' && unreadCount > 0 ? unreadCount : undefined,
  }))

  return (
    <div className="container page-pad">
      <div className="section-head">
        <div>
          <div className="mb-16" style={{ marginBottom: 8 }}>
            <span className="badge badge-cyan">User Workspace</span>
          </div>
          <h2>Welcome back, {user?.username || 'Member'}</h2>
          <p>Manage campaigns, track INR receipts & Sepolia hashes, and review security notifications.</p>
        </div>
        <div className="flex gap-8" style={{ flexWrap: 'wrap' }}>
          <Link to="/campaigns" className="btn btn-outline btn-sm">Browse Campaigns</Link>
          <Link to="/create-campaign" className="btn btn-primary btn-sm">+ New Campaign</Link>
        </div>
      </div>

      {justSubmitted && (
        <div className="flex-col gap-16 mb-24">
          <Alert type="success">
            <div>
              <strong>Campaign {createdCampaignForDocs?.id ? `#${createdCampaignForDocs.id} ` : ''}submitted for review!</strong> It will appear publicly once an administrator approves it.
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                style={{ marginLeft: 8 }}
                onClick={() => {
                  setJustSubmitted(false)
                  setCreatedCampaignForDocs(null)
                }}
              >
                Dismiss
              </button>
            </div>
          </Alert>
          {createdCampaignForDocs?.id && (
            <CampaignDocumentUploader
              campaignId={createdCampaignForDocs.id}
              campaignTitle={createdCampaignForDocs.title}
              defaultEmail={user?.email || ''}
              isAdmin={Boolean(user?.is_admin)}
            />
          )}
        </div>
      )}
      {user && !user.profile_complete && (
        <Alert type="info">
          <div>
            Your profile details are incomplete.{' '}
            <button type="button" className="btn btn-outline btn-sm" style={{ marginLeft: 8 }} onClick={() => setTab('Profile')}>
              Complete Profile
            </button>
          </div>
        </Alert>
      )}

      <div className="grid-4 mb-24">
        <StatMetricCard
          label="Total Donated"
          value={loading ? '—' : formatInr(totalDonated)}
          numericTarget={!loading && !loadError ? totalDonated : undefined}
          formatValue={(n) => formatInr(n, 0)}
          helper="Excludes refunded payments"
          tone="cyan"
          icon="💚"
        />
        <StatMetricCard
          label="Total Raised"
          value={loading ? '—' : formatInr(totalRaised)}
          numericTarget={!loading && !loadError ? totalRaised : undefined}
          formatValue={(n) => formatInr(n, 0)}
          helper={`${approvedCount} approved campaign${approvedCount === 1 ? '' : 's'}`}
          tone="violet"
          icon="₹"
        />
        <StatMetricCard
          label="My Campaigns"
          value={loading ? '—' : campaigns.length}
          numericTarget={!loading && !loadError ? campaigns.length : undefined}
          helper="Submitted fundraising ideas"
          tone="verified"
          icon="🚀"
        />
        <StatMetricCard
          label="Unread Alerts"
          value={loading ? '—' : unreadCount}
          numericTarget={!loading && !loadError ? unreadCount : undefined}
          delta={unreadCount > 0 ? 'Action needed' : 'All read'}
          tone={unreadCount > 0 ? 'pending' : 'verified'}
          icon="🔔"
        />
      </div>

      {loadError && <ErrorState message={loadError} onRetry={loadAll} />}

      {loading && !loadError ? (
        <div className="flex-col gap-16">
          <div className="grid-2">
            <SkeletonCard lines={2} />
            <SkeletonCard lines={2} />
          </div>
          <SkeletonTable rows={4} columns={5} />
        </div>
      ) : !loadError && (
        <DashboardSidebar
          title="My Dashboard"
          subtitle={user?.is_admin ? 'Admin Privileges' : 'Creator & Donor'}
          items={sidebarItems}
          activeId={tab}
          onSelect={setTab}
        >
          {tab === 'Overview' && (
            <OverviewTab campaigns={campaigns} donations={donations} notifications={notifications} stats={stats} />
          )}
          {tab === 'My Campaigns' && (
            <CampaignsTab
              campaigns={campaigns}
              userEmail={user?.email || ''}
              isAdmin={Boolean(user?.is_admin)}
              reload={loadAll}
              onCampaignMutated={(id, res) => {
                setCampaigns((prev) => {
                  if (res?.action === 'archived') {
                    return prev.map((c) => (c.id === id ? { ...c, is_active: false, can_archive: false } : c))
                  }
                  return prev.filter((c) => c.id !== id)
                })
              }}
              showToast={showToast}
            />
          )}
          {tab === 'My Donations' && (
            <DonationsTab
              donations={donations}
              payments={payments}
              donorName={user?.full_name || user?.username}
              isSandbox={isSandbox}
              reload={loadAll}
              showToast={showToast}
            />
          )}
          {tab === 'Notifications' && (
            <NotificationsTab notifications={notifications} reload={loadAll} showToast={showToast} />
          )}
          {tab === 'Profile' && (
            <ProfileTab user={user} refreshUser={refreshUser} showToast={showToast} />
          )}
          {tab === 'Password' && <PasswordTab showToast={showToast} />}
        </DashboardSidebar>
      )}
    </div>
  )
}

function OverviewTab({ campaigns, donations, notifications, stats }) {
  const urgent = notifications.filter((n) => n.type === 'danger' && !n.is_read)
  const verifiedCount = stats.filter((s) => !s.suspicious).length
  const onChainCount = stats.filter((s) => Boolean(s.tx_hash)).length
  const chartPoints = stats.map((s) => ({
    label: String(s.date || '').slice(5) || s.date,
    value: Number(s.amount || 0),
    flagged: Boolean(s.suspicious),
  }))

  return (
    <div className="flex-col gap-16">
      {urgent.map((n) => (
        <Alert key={n.id} type="danger">
          <strong>{n.title}</strong>
          <div className="mt-8">{n.message}</div>
        </Alert>
      ))}

      <div className="grid-2">
        <GlassCard
          title="My Campaigns"
          headerAction={<Link to="/create-campaign" className="btn btn-outline btn-sm">+ Create</Link>}
        >
          {campaigns.length === 0 ? (
            <p className="text-sm text-dim" style={{ margin: 0 }}>
              No campaigns yet. <Link to="/create-campaign" style={{ color: 'var(--cyan-2)' }}>Start one →</Link>
            </p>
          ) : (
            campaigns.slice(0, 4).map((c) => (
              <div key={c.id} className="flex-between mt-16" style={{ fontSize: 14, gap: 10 }}>
                <Link to={`/campaigns/${c.id}`} style={{ color: 'var(--ink)', fontWeight: 500 }}>{c.title}</Link>
                <StatusBadge status={c.status} />
              </div>
            ))
          )}
        </GlassCard>

        <GlassCard
          title="Recent Donations"
          headerAction={<Link to="/campaigns" className="btn btn-outline btn-sm">Explore</Link>}
        >
          {donations.length === 0 ? (
            <p className="text-sm text-dim" style={{ margin: 0 }}>
              No donations yet. <Link to="/campaigns" style={{ color: 'var(--cyan-2)' }}>Browse campaigns →</Link>
            </p>
          ) : (
            donations.slice(0, 4).map((d) => (
              <div key={d.id} className="flex-between mt-16" style={{ fontSize: 14, gap: 10 }}>
                <Link to={`/campaigns/${d.campaign_id}`} style={{ color: 'var(--ink)', fontWeight: 500 }}>{d.campaign_title}</Link>
                <span className="mono" style={{ color: 'var(--cyan-2)' }}>{formatDonationAmount(d, null)}</span>
              </div>
            ))
          )}
        </GlassCard>
      </div>

      <TrendChart
        title={`Donation Activity & Verification (${verifiedCount}/${stats.length || 0} normal · ${onChainCount} on-chain)`}
        points={chartPoints}
        formatValue={(v) => formatInr(v, 0)}
        emptyMessage="Make your first verified donation to populate your activity chart."
      />
    </div>
  )
}

function StatusBadge({ status }) {
  const map = { pending: 'badge-pending', approved: 'badge-verified', rejected: 'badge-danger' }
  return <span className={`badge ${map[status] || 'badge-neutral'}`}>{status}</span>
}

function CampaignsTab({ campaigns, userEmail = '', isAdmin = false, reload, onCampaignMutated, showToast }) {
  const [editing, setEditing] = useState(null)
  const [docsCampaign, setDocsCampaign] = useState(null)
  const [permTarget, setPermTarget] = useState(null)
  const [permBusy, setPermBusy] = useState(false)
  const [permBlockedNotice, setPermBlockedNotice] = useState(null)
  const [permFallbackAnon, setPermFallbackAnon] = useState(false)
  const [form, setForm] = useState({ title: '', description: '', goal_amount: '' })
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [page, setPage] = useState(1)

  const handleConfirmPermanentDelete = async (confirmTitle) => {
    if (!permTarget || permBusy) return
    setPermBusy(true)
    setErr('')
    try {
      const res = await permanentDeleteArchivedCampaign(permTarget.id, confirmTitle)
      const text = res.message || `Archived campaign #${permTarget.id} was permanently deleted.`
      if (docsCampaign?.id === permTarget.id) setDocsCampaign(null)
      setPermTarget(null)
      setPermBlockedNotice(null)
      setPermFallbackAnon(false)
      setMsg(text)
      showToast({ type: 'success', title: 'Permanently deleted', message: text })
      onCampaignMutated?.(permTarget.id, res)
      reload?.()
    } catch (error) {
      const payload = error?.response?.data || {}
      const text = extractApiError(error, 'Could not permanently delete archived campaign.')
      setPermBlockedNotice(text)
      if (error?.response?.status === 409 && payload.can_anonymize) {
        setPermFallbackAnon(true)
      } else {
        setErr(text)
      }
      showToast({ type: 'danger', title: 'Deletion blocked', message: text })
    } finally {
      setPermBusy(false)
    }
  }

  const handleConfirmAnonymize = async (confirmTitle) => {
    if (!permTarget || permBusy) return
    setPermBusy(true)
    setErr('')
    try {
      const res = await anonymizeArchivedCampaign(permTarget.id, confirmTitle)
      const text = res.message || 'Personal details anonymized while retaining protected records.'
      setPermTarget(null)
      setPermBlockedNotice(null)
      setPermFallbackAnon(false)
      setMsg(text)
      showToast({ type: 'success', title: 'Campaign anonymized', message: text })
      reload?.()
    } catch (error) {
      const text = extractApiError(error, 'Could not anonymize archived campaign.')
      setErr(text)
      showToast({ type: 'danger', title: 'Anonymization failed', message: text })
    } finally {
      setPermBusy(false)
    }
  }

  const deleteController = useCampaignDelete({
    onSuccess: (camp, res, mode) => {
      const text = res.message || (mode === 'archive' ? 'Campaign archived.' : 'Campaign deleted.')
      setErr('')
      setMsg(text)
      showToast({
        type: 'success',
        title: mode === 'archive' ? 'Campaign archived' : 'Campaign deleted',
        message: text,
      })
      onCampaignMutated?.(camp.id, res)
    },
    onError: (message) => {
      setMsg('')
      setErr(message)
      showToast({ type: 'danger', title: 'Action blocked', message })
    },
  })

  const startEdit = (c) => {
    setEditing(c.id)
    setForm({ title: c.title, description: c.description, goal_amount: String(c.goal_amount) })
    setMsg('')
    setErr('')
  }

  const saveEdit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setErr('')
    try {
      const { data } = await api.put(`/api/campaigns/${editing}`, form)
      setMsg(data.message)
      showToast({ type: 'success', title: 'Campaign updated', message: data.message })
      setEditing(null)
      reload()
    } catch (error) {
      setErr(error.response?.data?.error || 'Could not update campaign.')
    } finally {
      setBusy(false)
    }
  }

  if (campaigns.length === 0) {
    return (
      <EmptyState
        icon="🚀"
        title="No campaigns created yet"
        message="Launch your first fundraising campaign and submit it for administrator verification."
        action={<Link to="/create-campaign" className="btn btn-primary btn-sm">+ New Campaign</Link>}
      />
    )
  }

  const visibleRows = campaigns.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)

  return (
    <div className="flex-col gap-16">
      {msg && <Alert type="success">{msg}</Alert>}
      {err && <Alert type="danger">{err}</Alert>}

      {editing && (
        <GlassCard title="Edit & Resubmit Campaign">
          <form onSubmit={saveEdit}>
            <div className="field"><label>Title</label><input required value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></div>
            <div className="field"><label>Description</label><textarea required value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
            <div className="field"><label>Goal (₹)</label><input type="number" min="100" max="10000000" required value={form.goal_amount} onChange={(e) => setForm({ ...form, goal_amount: e.target.value })} /></div>
            <div className="flex gap-8">
              <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>{busy ? 'Saving…' : 'Save & Resubmit'}</button>
              <button type="button" className="btn btn-outline btn-sm" onClick={() => setEditing(null)}>Cancel</button>
            </div>
          </form>
        </GlassCard>
      )}

      <div className="glass-card table-scroll">
        <table className="data-table">
          <thead>
            <tr><th>Title</th><th>Goal</th><th>Raised</th><th>Progress</th><th>Donations</th><th>Status</th><th>Actions</th></tr>
          </thead>
          <tbody>
            {visibleRows.map((c) => {
              const isArchived = c.is_active === false || c.is_active === 0
              return (
                <tr key={c.id}>
                  <td style={{ fontWeight: 600, color: 'var(--ink)' }}>{c.title}</td>
                  <td className="mono">{formatCampaignAmount(c, 'goal')}</td>
                  <td className="mono" style={{ color: 'var(--cyan-2)' }}>{formatCampaignAmount(c, 'current')}</td>
                  <td className="mono">{c.progress}%</td>
                  <td className="mono">{c.donation_count}</td>
                  <td>
                    {isArchived ? (
                      <span className="badge badge-neutral">Archived</span>
                    ) : (
                      <StatusBadge status={c.status} />
                    )}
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
                      {!isArchived && c.status !== 'approved' && (
                        <button type="button" className="btn btn-outline btn-sm" onClick={() => startEdit(c)}>Edit</button>
                      )}
                      {isArchived && isAdmin ? (
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          aria-label={`Delete permanently ${c.title}`}
                          onClick={() => {
                            setMsg('')
                            setErr('')
                            setPermBlockedNotice(null)
                            setPermFallbackAnon(false)
                            setPermTarget(c)
                          }}
                        >
                          Delete Permanently
                        </button>
                      ) : (
                        <CampaignDeleteButton
                          campaign={c}
                          forceAuthorized
                          disabled={deleteController.busy}
                          onTrigger={(camp, mode) => {
                            setMsg('')
                            setErr('')
                            deleteController.openModal(camp, mode)
                          }}
                        />
                      )}
                    </div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      <PaginationBar page={page} pageSize={PAGE_SIZE} totalItems={campaigns.length} onPageChange={setPage} />

      {docsCampaign && (
        <div className="flex-col gap-8">
          <div className="flex-between">
            <strong className="text-sm">Supporting Documents for Campaign #{docsCampaign.id}</strong>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setDocsCampaign(null)}>
              Close Docs Panel
            </button>
          </div>
          <CampaignDocumentUploader
            campaignId={docsCampaign.id}
            campaignTitle={docsCampaign.title}
            defaultEmail={userEmail}
            isAdmin={isAdmin}
          />
        </div>
      )}

      <CampaignDeleteModal
        target={deleteController.target}
        mode={deleteController.mode}
        busy={deleteController.busy}
        onConfirm={deleteController.confirm}
        onCancel={deleteController.closeModal}
      />

      <PermanentDeleteOrAnonymizeModal
        campaign={permTarget}
        mode={permFallbackAnon ? 'anonymize' : 'permanent-delete'}
        busy={permBusy}
        blockedNotice={permBlockedNotice}
        canFallbackAnonymize={permFallbackAnon}
        onConfirmPermanentDelete={(title) => void handleConfirmPermanentDelete(title)}
        onConfirmAnonymize={(title) => void handleConfirmAnonymize(title)}
        onClose={() => {
          if (!permBusy) {
            setPermTarget(null)
            setPermBlockedNotice(null)
            setPermFallbackAnon(false)
          }
        }}
      />
    </div>
  )
}

function DonationsTab({ donations, payments = [], donorName, isSandbox = false, reload, showToast }) {
  const [syncMsg, setSyncMsg] = useState('')
  const [syncErr, setSyncErr] = useState('')
  const [activeReceipt, setActiveReceipt] = useState(null)
  const [donPage, setDonPage] = useState(1)
  const [payPage, setPayPage] = useState(1)

  const syncPending = async (paymentId) => {
    setSyncMsg('')
    setSyncErr('')
    try {
      const { data } = await api.post(`/api/payments/${paymentId}/sync`)
      const text = data.message || `Payment status: ${data.status || data.payment_status}`
      setSyncMsg(text)
      showToast({ type: 'info', title: 'Payment status synced', message: text })
      reload?.()
    } catch (err) {
      setSyncErr(err.response?.data?.error || 'Could not sync payment status.')
    }
  }

  const settleDemoPending = async (p) => {
    setSyncMsg('')
    setSyncErr('')
    try {
      await api.post('/api/payments/sandbox/simulate', {
        order_id: p.provider_order_id,
        payment_method: p.payment_method,
        outcome: 'captured',
      })
      const { data } = await api.post(`/api/payments/${p.id}/sync`)
      const text = data.message || 'Demo payment settled and verified.'
      setSyncMsg(text)
      showToast({ type: 'success', title: 'Sandbox payment verified', message: text })
      reload?.()
    } catch (err) {
      setSyncErr(err.response?.data?.error || 'Could not complete demo payment.')
    }
  }

  const payStatusBadge = (status) => {
    const s = String(status || 'paid').toLowerCase()
    if (s === 'paid') return <span className="badge badge-verified">Paid</span>
    if (s === 'pending') return <span className="badge badge-pending">Pending</span>
    if (s === 'failed') return <span className="badge badge-danger">Failed</span>
    if (s === 'refunded') return <span className="badge badge-neutral">Refunded</span>
    if (s === 'cancelled') return <span className="badge badge-neutral">Cancelled</span>
    return <span className="badge badge-neutral">{s}</span>
  }

  if (donations.length === 0 && payments.length === 0) {
    return (
      <EmptyState
        icon="💚"
        title="No donations recorded yet"
        message="Explore approved campaigns and track every verified INR receipt and Sepolia transaction here."
        action={<Link to="/campaigns" className="btn btn-primary btn-sm">Browse Campaigns</Link>}
      />
    )
  }

  const visibleDonations = donations.slice((donPage - 1) * PAGE_SIZE, donPage * PAGE_SIZE)
  const visiblePayments = payments.slice((payPage - 1) * PAGE_SIZE, payPage * PAGE_SIZE)

  return (
    <div className="flex-col gap-16">
      {syncMsg && <Alert type="info">{syncMsg}</Alert>}
      {syncErr && <Alert type="danger">{syncErr}</Alert>}

      {donations.length > 0 && (
        <>
          <div className="glass-card table-scroll">
            <table className="data-table">
              <thead>
                <tr><th>Campaign</th><th>Amount</th><th>Method</th><th>Payment</th><th>ML Score</th><th>Review</th><th>Blockchain</th><th>Date</th><th>Receipt</th></tr>
              </thead>
              <tbody>
                {visibleDonations.map((d) => (
                  <tr key={d.id}>
                    <td><Link to={`/campaigns/${d.campaign_id}`} style={{ color: 'var(--ink)', fontWeight: 500 }}>{d.campaign_title}</Link></td>
                    <td className="mono">{formatDonationAmount(d, null)}</td>
                    <td className="text-sm">{String(d.payment_method || 'legacy').toUpperCase()}</td>
                    <td>{payStatusBadge(d.payment_status || 'paid')}</td>
                    <td className="mono text-sm">{d.anomaly_score?.toFixed?.(3) ?? '—'}</td>
                    <td>
                      {d.review_status === 'cleared'
                        ? <span className="badge badge-verified">Verified</span>
                        : d.is_suspicious
                          ? <span className="badge badge-pending">Under review</span>
                          : <span className="badge badge-verified">Normal</span>}
                    </td>
                    <td>
                      <HashChip
                        hash={d.tx_hash || ''}
                        href={d.tx_hash ? `${ETHERSCAN_BASE}${d.tx_hash}` : undefined}
                        prefixLength={8}
                        suffixLength={4}
                      />
                    </td>
                    <td className="text-sm text-dim">{new Date(d.donated_at).toLocaleDateString()}</td>
                    <td>
                      <button type="button" className="btn btn-outline btn-sm" onClick={() => setActiveReceipt(d)}>
                        Receipt
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <PaginationBar page={donPage} pageSize={PAGE_SIZE} totalItems={donations.length} onPageChange={setDonPage} />
        </>
      )}

      {payments.length > 0 && (
        <>
          <div className="glass-card table-scroll">
            <div style={{ padding: '14px 16px', borderBottom: '1px solid var(--line)', fontWeight: 700, color: 'var(--ink)' }}>
              Payment Gateway Transactions ({payments.length})
            </div>
            <table className="data-table">
              <thead><tr><th>Campaign</th><th>Amount</th><th>Method</th><th>Status</th><th>Order ID</th><th>Details</th><th>Date</th></tr></thead>
              <tbody>
                {visiblePayments.map((p) => (
                  <tr key={p.id}>
                    <td><Link to={`/campaigns/${p.campaign_id}`}>{p.campaign_title}</Link></td>
                    <td className="mono">{formatDonationAmount(p, null)}</td>
                    <td className="text-sm">{String(p.payment_method || 'upi').toUpperCase()}</td>
                    <td>{payStatusBadge(p.status)}</td>
                    <td className="mono text-sm">{p.provider_order_id || '—'}</td>
                    <td className="text-sm text-dim">
                      {p.status === 'pending' ? (
                        <div className="flex gap-8">
                          <button type="button" className="btn btn-outline btn-sm" onClick={() => syncPending(p.id)}>
                            Check Status
                          </button>
                          {isSandbox && (
                            <button type="button" className="btn btn-verified btn-sm" onClick={() => settleDemoPending(p)}>
                              Complete Demo
                            </button>
                          )}
                        </div>
                      ) : (p.failure_reason || '—')}
                    </td>
                    <td className="text-sm text-dim">{new Date(p.created_at).toLocaleDateString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <PaginationBar page={payPage} pageSize={PAGE_SIZE} totalItems={payments.length} onPageChange={setPayPage} />
        </>
      )}

      <DonationReceiptModal
        donation={activeReceipt}
        donorName={donorName}
        etherscanBase={ETHERSCAN_BASE}
        onClose={() => setActiveReceipt(null)}
      />
    </div>
  )
}

function NotificationsTab({ notifications, reload, showToast }) {
  const [busy, setBusy] = useState(false)

  const markRead = async (id) => {
    await api.post(`/api/notifications/${id}/read`)
    reload()
  }

  const markAllRead = async () => {
    setBusy(true)
    try {
      await api.post('/api/notifications/read-all')
      showToast({ type: 'info', title: 'Notifications cleared', message: 'All alerts marked as read.' })
      reload()
    } finally {
      setBusy(false)
    }
  }

  if (notifications.length === 0) {
    return (
      <EmptyState
        icon="🔔"
        title="No notifications yet"
        message="Security notices, campaign approvals, and risk review updates appear here."
      />
    )
  }
  const hasUnread = notifications.some((n) => !n.is_read)

  return (
    <div>
      {hasUnread && (
        <div className="flex-between mb-16">
          <span className="text-sm text-dim">Select any unread alert to mark it read.</span>
          <button type="button" className="btn btn-outline btn-sm" disabled={busy} onClick={markAllRead}>
            {busy ? 'Marking…' : 'Mark all as read'}
          </button>
        </div>
      )}
      {notifications.map((n) => (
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
          style={{ cursor: n.is_read ? 'default' : 'pointer', opacity: n.is_read ? 0.78 : 1 }}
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

function ProfileTab({ user, refreshUser, showToast }) {
  const [form, setForm] = useState({
    full_name: user?.full_name || '', phone: user?.phone || '',
    street_address: user?.street_address || '', city: user?.city || '',
    country: user?.country || '', bio: user?.bio || '',
  })
  const [msg, setMsg] = useState('')
  const [isErr, setIsErr] = useState(false)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (user) {
      setForm({
        full_name: user.full_name || '', phone: user.phone || '',
        street_address: user.street_address || '', city: user.city || '',
        country: user.country || '', bio: user.bio || '',
      })
    }
  }, [user])

  const update = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  const save = async (e) => {
    e.preventDefault()
    setBusy(true)
    setMsg('')
    setIsErr(false)
    try {
      const { data } = await api.put('/api/auth/profile', form)
      await refreshUser()
      const text = data.profile_complete ? 'Profile complete!' : 'Profile updated.'
      setMsg(text)
      showToast({ type: 'success', title: 'Profile saved', message: text })
    } catch (err) {
      setIsErr(true)
      setMsg(err.response?.data?.error || 'Could not update profile.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <GlassCard
      title="My Profile"
      subtitle="Required details unlock campaign creation and INR donations."
      badge={user?.profile_complete ? <span className="badge badge-verified">Complete</span> : <span className="badge badge-pending">Incomplete</span>}
    >
      {msg && <Alert type={isErr ? 'danger' : 'success'}>{msg}</Alert>}
      <form onSubmit={save} style={{ maxWidth: 560 }}>
        <div className="field"><label htmlFor="profile-username">Username</label><input id="profile-username" value={user?.username || ''} disabled /></div>
        <div className="field"><label htmlFor="profile-email">Email</label><input id="profile-email" value={user?.email || ''} disabled /></div>
        <div className="field"><label htmlFor="profile-fullname">Full name *</label><input id="profile-fullname" required value={form.full_name} onChange={update('full_name')} /></div>
        <div className="field"><label htmlFor="profile-phone">Phone number *</label><input id="profile-phone" required value={form.phone} onChange={update('phone')} /></div>
        <div className="field"><label htmlFor="profile-address">Street address *</label><input id="profile-address" required value={form.street_address} onChange={update('street_address')} /></div>
        <div className="grid-2">
          <div className="field"><label htmlFor="profile-city">City *</label><input id="profile-city" required value={form.city} onChange={update('city')} /></div>
          <div className="field"><label htmlFor="profile-country">Country *</label><input id="profile-country" required value={form.country} onChange={update('country')} /></div>
        </div>
        <div className="field"><label htmlFor="profile-bio">Short bio (optional)</label><textarea id="profile-bio" value={form.bio} onChange={update('bio')} /></div>
        <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? 'Saving…' : 'Save Profile'}</button>
      </form>
    </GlassCard>
  )
}

function PasswordTab({ showToast }) {
  const keystroke = useKeystroke()
  const [form, setForm] = useState({ current_password: '', new_password: '', confirm: '' })
  const [msg, setMsg] = useState('')
  const [isErr, setIsErr] = useState(false)
  const [busy, setBusy] = useState(false)

  const update = (k) => (e) => {
    const val = e.target.value
    setForm((prev) => ({ ...prev, [k]: val }))
    if (k === 'new_password' && val === '') keystroke.reset()
  }

  const save = async (e) => {
    e.preventDefault()
    setMsg('')
    setIsErr(false)
    if (form.new_password !== form.confirm) {
      setIsErr(true)
      return setMsg('New passwords do not match.')
    }
    setBusy(true)
    try {
      await api.put('/api/auth/password', {
        current_password: form.current_password,
        new_password: form.new_password,
        keystroke: { features: keystroke.getFeatures() },
      })
      const text = 'Password updated successfully. Your keystroke baseline has been updated.'
      setMsg(text)
      showToast({ type: 'success', title: 'Security updated', message: text })
      setForm({ current_password: '', new_password: '', confirm: '' })
      keystroke.reset()
    } catch (err) {
      setIsErr(true)
      setMsg(err.response?.data?.error || 'Could not update password.')
      keystroke.reset()
    } finally {
      setBusy(false)
    }
  }

  return (
    <GlassCard
      title="Change Password & Biometric Baseline"
      subtitle="Type your new password naturally to refresh your typing security profile."
    >
      {msg && <Alert type={isErr ? 'danger' : 'success'}>{msg}</Alert>}
      <form onSubmit={save} style={{ maxWidth: 460 }}>
        <PasswordField
          id="current-password"
          label="Current password"
          value={form.current_password}
          onChange={update('current_password')}
          autoComplete="current-password"
        />
        <PasswordField
          id="new-password"
          label="New password"
          value={form.new_password}
          onChange={update('new_password')}
          autoComplete="new-password"
          keystrokeBind={keystroke.bind()}
        />
        <div className="field-hint" style={{ marginTop: -12, marginBottom: 16 }}>
          Type naturally — your new password typing rhythm updates your login baseline.
        </div>
        <PasswordField
          id="confirm-new-password"
          label="Confirm new password"
          value={form.confirm}
          onChange={update('confirm')}
          autoComplete="new-password"
        />
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {busy && <span className="spinner" />}
          {busy ? 'Updating…' : 'Update Password'}
        </button>
      </form>
    </GlassCard>
  )
}
