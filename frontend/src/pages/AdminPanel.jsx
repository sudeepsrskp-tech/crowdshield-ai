import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import api from '../api'
import Alert from '../components/Alert'
import { formatInr, formatCampaignAmount, formatDonationAmount } from '../utils/currency'

const TABS = ['Overview', 'Pending Campaigns', 'All Campaigns', 'Donations', 'Payments', 'Risk Queue', 'Alerts', 'Users & Blocks', 'Keystroke / PoW Logs', 'Blockchain Panel']
const ETHERSCAN_BASE = 'https://sepolia.etherscan.io/tx/'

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
  const [tab, setTab] = useState('Overview')
  const [stats, setStats] = useState(null)
  const [statsErr, setStatsErr] = useState('')

  const loadStats = () => {
    api.get('/api/admin/stats')
      .then(({ data }) => {
        setStats(data)
        setStatsErr('')
      })
      .catch((err) => setStatsErr(err.response?.data?.error || 'Could not load admin statistics.'))
  }
  useEffect(() => { loadStats() }, [])

  return (
    <div className="container page-pad">
      <div className="section-head">
        <div>
          <h2>⚡ Admin Panel</h2>
          <p>Campaign approval, fraud monitoring, users, and blockchain verification — all in one place.</p>
        </div>
      </div>

      {statsErr && <Alert type="danger">{statsErr}</Alert>}

      {stats && (
        <div className="stat-strip mb-24">
          <div className="stat-cell"><div className="stat-num">{stats.total_donations}</div><div className="stat-label">Total transactions</div></div>
          <div className="stat-cell"><div className="stat-num">{stats.suspicious_count}</div><div className="stat-label">ML flagged</div></div>
          <div className="stat-cell"><div className="stat-num">{formatInr(stats.total_amount)}</div><div className="stat-label">Total volume</div></div>
          <div className="stat-cell"><div className="stat-num">{stats.blockchain_count}</div><div className="stat-label">On blockchain</div></div>
          <div className="stat-cell"><div className="stat-num">{stats.pending_campaigns}</div><div className="stat-label">Pending campaigns</div></div>
          <div className="stat-cell"><div className="stat-num">{stats.currently_blocked_users}</div><div className="stat-label">Blocked logins</div></div>
        </div>
      )}

      <div className="tabs">
        {TABS.map((t) => (
          <div key={t} className={`tab ${tab === t ? 'active' : ''}`} onClick={() => setTab(t)}>
            {t}
            {t === 'Payments' && stats?.pending_payments > 0 ? ` (${stats.pending_payments})` : ''}
            {t === 'Alerts' && stats?.unread_alerts > 0 ? ` (${stats.unread_alerts})` : ''}
            {t === 'Risk Queue' && stats?.pending_risk_events > 0 ? ` (${stats.pending_risk_events})` : ''}
          </div>
        ))}
      </div>

      {tab === 'Overview' && stats && <OverviewTab stats={stats} />}
      {tab === 'Pending Campaigns' && <CampaignsReviewTab statusFilter="pending" onChange={loadStats} />}
      {tab === 'All Campaigns' && <AllCampaignsTab onChange={loadStats} />}
      {tab === 'Donations' && <DonationsTab onChange={loadStats} />}
      {tab === 'Payments' && <PaymentsTab onChange={loadStats} />}
      {tab === 'Risk Queue' && <RiskQueueTab onChange={loadStats} />}
      {tab === 'Alerts' && <AlertsTab onChange={loadStats} />}
      {tab === 'Users & Blocks' && <UsersTab onChange={loadStats} />}
      {tab === 'Keystroke / PoW Logs' && <KeystrokeLogsTab />}
      {tab === 'Blockchain Panel' && <BlockchainTab />}
    </div>
  )
}

function OverviewTab({ stats }) {
  const fraudRate = stats.total_donations > 0 ? ((stats.suspicious_count / stats.total_donations) * 100).toFixed(1) : 0
  const chainRate = stats.total_donations > 0 ? ((stats.blockchain_count / stats.total_donations) * 100).toFixed(1) : 0
  return (
    <div className="grid-2">
      <div className="card card-pad">
        <h3 style={{ fontSize: 16 }}>Fraud Detection Rate</h3>
        <div className="progress mt-16" style={{ height: 10 }}>
          <div className="progress-fill" style={{ width: `${fraudRate}%`, background: 'linear-gradient(90deg,#E2A63B,#c23b3d)' }} />
        </div>
        <p className="text-sm text-dim mt-8">{fraudRate}% of transactions flagged suspicious by the ML anomaly detector.</p>
        <p className="text-sm text-dim mt-16">Average donation: <strong className="mono">{formatInr(stats.avg_amount, 2)}</strong></p>
      </div>

      <div className="card card-pad">
        <h3 style={{ fontSize: 16 }}>ML Model & Ledger Health</h3>
        <p className="text-sm text-dim mt-16">
          Detector mode:{' '}
          <span className={`badge ${stats.ml?.model_loaded ? 'badge-verified' : 'badge-pending'}`}>
            {stats.ml?.mode || 'Unknown'}
          </span>
        </p>
        {stats.ml?.n_estimators && (
          <p className="text-sm text-dim mt-8">
            Estimators: <span className="mono">{stats.ml.n_estimators}</span> · Contamination:{' '}
            <span className="mono">{stats.ml.contamination}</span>
          </p>
        )}
        <div className="progress mt-16" style={{ height: 10 }}>
          <div className="progress-fill" style={{ width: `${chainRate}%` }} />
        </div>
        <p className="text-sm text-dim mt-8">{chainRate}% of donations recorded on Ethereum Sepolia.</p>
      </div>
    </div>
  )
}

function CampaignsReviewTab({ statusFilter, onChange }) {
  const [rows, setRows] = useState(null)
  const [rejectingId, setRejectingId] = useState(null)
  const [reason, setReason] = useState('')
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const load = () => {
    api.get(`/api/admin/campaigns?status=${statusFilter}`)
      .then(({ data }) => { setRows(data); setErr('') })
      .catch((error) => setErr(error.response?.data?.error || 'Could not load pending campaigns.'))
  }
  useEffect(() => { load() }, [])

  const act = async (id, action, payload = {}) => {
    setErr('')
    setMsg('')
    try {
      const { data } = await api.post(`/api/admin/campaigns/${id}/${action}`, payload)
      setMsg(data.message)
      setRejectingId(null)
      setReason('')
      load()
      onChange?.()
    } catch (error) {
      setErr(error.response?.data?.error || `Could not ${action} campaign.`)
    }
  }

  if (rows && rows.length === 0) return <div className="empty-state card"><div className="icon">✅</div><p>No pending campaigns. All caught up.</p></div>
  return (
    <div className="flex-col gap-16">
      {msg && <Alert type="success">{msg}</Alert>}
      {err && <Alert type="danger">{err}</Alert>}
      <div className="card table-scroll">
        <table className="data-table">
          <thead><tr><th>Campaign</th><th>Creator</th><th>Goal</th><th>Submitted</th><th>Actions</th></tr></thead>
          <tbody>
            {rows?.map((c) => (
              <tr key={c.id}>
                <td style={{ maxWidth: 360 }}>
                  <div style={{ fontWeight: 600 }}>{c.title}</div>
                  <div className="text-sm text-dim mt-8" style={{ whiteSpace: 'pre-line' }}>{c.description}</div>
                </td>
                <td>{c.creator_name}</td>
                <td className="mono">{formatCampaignAmount(c, 'goal')}</td>
                <td className="text-sm text-dim">{new Date(c.created_at).toLocaleDateString()}</td>
                <td>
                  <div className="flex gap-8" style={{ flexWrap: 'wrap' }}>
                    <Link to={`/campaigns/${c.id}`} className="btn btn-outline btn-sm">Preview</Link>
                    <button className="btn btn-verified btn-sm" onClick={() => act(c.id, 'approve')}>Approve</button>
                    {rejectingId === c.id ? (
                      <div className="flex gap-8" style={{ alignItems: 'center' }}>
                        <input
                          style={{ width: 160, padding: '5px 8px', fontSize: 12.5, border: '1px solid var(--line)', borderRadius: 6 }}
                          value={reason}
                          onChange={(e) => setReason(e.target.value)}
                          placeholder="Reason (optional)"
                        />
                        <button className="btn btn-danger btn-sm" onClick={() => act(c.id, 'reject', { reason })}>Confirm</button>
                        <button className="btn btn-outline btn-sm" onClick={() => { setRejectingId(null); setReason('') }}>Cancel</button>
                      </div>
                    ) : (
                      <button className="btn btn-danger btn-sm" onClick={() => setRejectingId(c.id)}>Reject</button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function AllCampaignsTab({ onChange }) {
  const [rows, setRows] = useState(null)
  const [err, setErr] = useState('')
  const load = () => api.get('/api/admin/campaigns')
    .then(({ data }) => { setRows(data); setErr('') })
    .catch((e) => setErr(e.response?.data?.error || 'Could not load campaigns.'))
  useEffect(() => { load() }, [])

  const toggleActive = async (id) => {
    try {
      await api.post(`/api/admin/campaigns/${id}/toggle-active`)
      load()
      onChange?.()
    } catch (e) {
      setErr(e.response?.data?.error || 'Could not toggle campaign.')
    }
  }

  const badgeMap = { pending: 'badge-pending', approved: 'badge-verified', rejected: 'badge-danger' }

  return (
    <div className="flex-col gap-16">
      {err && <Alert type="danger">{err}</Alert>}
      <div className="card table-scroll">
        <table className="data-table">
          <thead><tr><th>Title</th><th>Creator</th><th>Goal</th><th>Raised</th><th>Status</th><th>Active</th><th>Actions</th></tr></thead>
          <tbody>
            {rows?.map((c) => (
              <tr key={c.id}>
                <td>{c.title}</td>
                <td>{c.creator_name}</td>
                <td className="mono">{formatCampaignAmount(c, 'goal')}</td>
                <td className="mono">{formatCampaignAmount(c, 'current')}</td>
                <td><span className={`badge ${badgeMap[c.status]}`}>{c.status}</span></td>
                <td>{c.is_active ? <span className="badge badge-verified">Active</span> : <span className="badge badge-neutral">Inactive</span>}</td>
                <td>
                  <div className="flex gap-8">
                    <Link to={`/campaigns/${c.id}`} className="btn btn-outline btn-sm">View</Link>
                    <button className="btn btn-outline btn-sm" onClick={() => toggleActive(c.id)}>Toggle</button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function DonationsTab({ onChange }) {
  const [showSuspicious, setShowSuspicious] = useState(false)
  const [rows, setRows] = useState(null)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const load = () => {
    api.get(`/api/admin/donations${showSuspicious ? '?suspicious=true' : ''}`)
      .then(({ data }) => { setRows(data); setErr('') })
      .catch((e) => setErr(e.response?.data?.error || 'Could not load donations.'))
  }

  useEffect(() => { load() }, [showSuspicious])

  const review = async (id, action) => {
    setMsg('')
    setErr('')
    try {
      const { data } = await api.post(`/api/admin/donations/${id}/review`, { action })
      setMsg(data.message)
      load()
      onChange?.()
    } catch (e) {
      setErr(e.response?.data?.error || 'Could not update donation review.')
    }
  }

  const refundDonation = async (id) => {
    setMsg('')
    setErr('')
    try {
      await api.post(`/api/admin/donations/${id}/refund`, { reason: 'Refunded by administrator' })
      setMsg(`Donation #${id} refunded and deducted from campaign balance.`)
      load()
      onChange?.()
    } catch (e) {
      setErr(e.response?.data?.error || 'Could not refund donation.')
    }
  }

  return (
    <div>
      {msg && <Alert type="success">{msg}</Alert>}
      {err && <Alert type="danger">{err}</Alert>}
      <div className="flex gap-8 mb-16">
        <button className={`btn btn-sm ${!showSuspicious ? 'btn-primary' : 'btn-outline'}`} onClick={() => setShowSuspicious(false)}>All Donations</button>
        <button className={`btn btn-sm ${showSuspicious ? 'btn-primary' : 'btn-outline'}`} onClick={() => setShowSuspicious(true)}>ML-Flagged Only</button>
      </div>
      <div className="card table-scroll">
        <table className="data-table">
          <thead><tr><th>Donor</th><th>Campaign</th><th>Amount</th><th>Method</th><th>Payment</th><th>ML Score</th><th>Risk Level</th><th>Reason Codes</th><th>Status</th><th>Date</th><th>Chain</th><th>Review</th></tr></thead>
          <tbody>
            {rows?.map((d) => {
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
                  {d.tx_hash ? (
                    <a href={`${ETHERSCAN_BASE}${d.tx_hash}`} target="_blank" rel="noreferrer" className="hash-chip">
                      <span className="dot" />{d.tx_hash.slice(0, 10)}… ↗
                    </a>
                  ) : <span className="text-faint text-sm">—</span>}
                </td>
                <td>
                  <div className="flex gap-8">
                    {d.is_suspicious ? (
                      <button className="btn btn-verified btn-sm" onClick={() => review(d.id, 'clear')}>Clear Flag</button>
                    ) : (
                      <button className="btn btn-outline btn-sm" onClick={() => review(d.id, 'flag')}>Flag</button>
                    )}
                    {pStatus === 'paid' && (
                      <button className="btn btn-danger btn-sm" onClick={() => refundDonation(d.id)}>Refund</button>
                    )}
                  </div>
                </td>
              </tr>
              )
            })}
            {rows?.length === 0 && (
              <tr><td colSpan={12} className="text-center text-faint" style={{ padding: 24 }}>No matching donations found.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function PaymentsTab({ onChange }) {
  const [statusFilter, setStatusFilter] = useState('')
  const [rows, setRows] = useState(null)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const load = () => {
    api.get(`/api/admin/payments${statusFilter ? `?status=${statusFilter}` : ''}`)
      .then(({ data }) => { setRows(data); setErr('') })
      .catch((e) => setErr(e.response?.data?.error || 'Could not load payments.'))
  }
  useEffect(() => { load() }, [statusFilter])

  const refundPayment = async (paymentId) => {
    setMsg('')
    setErr('')
    try {
      const { data } = await api.post(`/api/admin/payments/${paymentId}/refund`, { reason: 'Admin initiated refund' })
      setMsg(`Payment #${paymentId} refunded${data.refund_id ? ` (${data.refund_id})` : ''}.`)
      load()
      onChange?.()
    } catch (e) {
      setErr(e.response?.data?.error || 'Could not process refund.')
    }
  }

  const badgeFor = (st) => {
    if (st === 'paid') return <span className="badge badge-verified">Paid</span>
    if (st === 'pending') return <span className="badge badge-pending">Pending</span>
    if (st === 'failed') return <span className="badge badge-danger">Failed</span>
    return <span className="badge badge-neutral">{st}</span>
  }

  return (
    <div>
      {msg && <Alert type="success">{msg}</Alert>}
      {err && <Alert type="danger">{err}</Alert>}
      <div className="flex gap-8 mb-16" style={{ flexWrap: 'wrap' }}>
        {['', 'pending', 'paid', 'failed', 'cancelled', 'refunded'].map((st) => (
          <button
            key={st || 'all'}
            className={`btn btn-sm ${statusFilter === st ? 'btn-primary' : 'btn-outline'}`}
            onClick={() => setStatusFilter(st)}
          >
            {st ? st.charAt(0).toUpperCase() + st.slice(1) : 'All'}
          </button>
        ))}
      </div>
      <div className="card table-scroll">
        <table className="data-table">
          <thead><tr><th>Donor</th><th>Campaign</th><th>Amount</th><th>Method</th><th>Status</th><th>Order / Payment ID</th><th>Notes</th><th>Date</th><th>Action</th></tr></thead>
          <tbody>
            {rows?.map((p) => (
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
                    <button className="btn btn-danger btn-sm" onClick={() => refundPayment(p.id)}>Refund</button>
                  )}
                </td>
              </tr>
            ))}
            {rows?.length === 0 && (
              <tr><td colSpan={9} className="text-center text-faint" style={{ padding: 24 }}>No payment transactions match this filter.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function RiskQueueTab({ onChange }) {
  const [rows, setRows] = useState(null)
  const [pendingOnly, setPendingOnly] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const load = () => {
    api.get(`/api/admin/risk-events${pendingOnly ? '?status=pending_review' : ''}`)
      .then(({ data }) => { setRows(data); setErr('') })
      .catch((e) => setErr(e.response?.data?.error || 'Could not load fraud risk events.'))
  }
  useEffect(() => { load() }, [pendingOnly])

  const reviewEvent = async (id, action) => {
    setMsg('')
    setErr('')
    try {
      const { data } = await api.post(`/api/admin/risk-events/${id}/review`, { action })
      setMsg(data.message)
      load()
      onChange?.()
    } catch (e) {
      setErr(e.response?.data?.error || 'Could not update risk review.')
    }
  }

  return (
    <div>
      {msg && <Alert type="success">{msg}</Alert>}
      {err && <Alert type="danger">{err}</Alert>}
      <div className="flex-between mb-16" style={{ gap: 12, flexWrap: 'wrap' }}>
        <p className="text-sm text-dim" style={{ margin: 0 }}>
          Risk events record behavioral reason codes and timestamps for human review without treating automated scores as proof of fraud.
        </p>
        <div className="flex gap-8">
          <button className={`btn btn-sm ${!pendingOnly ? 'btn-primary' : 'btn-outline'}`} onClick={() => setPendingOnly(false)}>All Events</button>
          <button className={`btn btn-sm ${pendingOnly ? 'btn-primary' : 'btn-outline'}`} onClick={() => setPendingOnly(true)}>Pending Review</button>
        </div>
      </div>
      <div className="card table-scroll">
        <table className="data-table">
          <thead><tr><th>Time</th><th>Entity</th><th>Account</th><th>Risk</th><th>Reason Codes</th><th>Status</th><th>Review</th></tr></thead>
          <tbody>
            {rows?.map((r) => {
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
                        <button className="btn btn-verified btn-sm" onClick={() => reviewEvent(r.id, 'clear')}>Clear</button>
                      )}
                      {r.review_status !== 'confirmed' && (
                        <button className="btn btn-outline btn-sm" onClick={() => reviewEvent(r.id, 'confirm')}>Confirm</button>
                      )}
                    </div>
                  </td>
                </tr>
              )
            })}
            {rows?.length === 0 && (
              <tr><td colSpan={7} className="text-center text-faint" style={{ padding: 24 }}>No matching risk events found.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function AlertsTab({ onChange }) {
  const [rows, setRows] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  const load = () => {
    api.get('/api/notifications')
      .then(({ data }) => { setRows(data); setErr('') })
      .catch((e) => setErr(e.response?.data?.error || 'Could not load alerts.'))
  }
  useEffect(() => { load() }, [])

  const markRead = async (id) => {
    await api.post(`/api/notifications/${id}/read`)
    load()
    onChange?.()
  }

  const markAllRead = async () => {
    setBusy(true)
    try {
      await api.post('/api/notifications/read-all')
      load()
      onChange?.()
    } finally {
      setBusy(false)
    }
  }

  if (err) return <Alert type="danger">{err}</Alert>
  if (!rows) return <p className="text-dim">Loading…</p>
  if (rows.length === 0) {
    return <div className="empty-state card"><div className="icon">🔔</div><p>No security or fraud alerts yet.</p></div>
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
        <div key={n.id} className={`notif-card ${n.type}`} onClick={() => !n.is_read && markRead(n.id)} style={{ cursor: n.is_read ? 'default' : 'pointer', opacity: n.is_read ? 0.8 : 1 }}>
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

function UsersTab({ onChange }) {
  const [users, setUsers] = useState(null)
  const [blocks, setBlocks] = useState(null)
  const [search, setSearch] = useState('')
  const [notifyTarget, setNotifyTarget] = useState(null)
  const [notifyMsg, setNotifyMsg] = useState('')
  const [feedback, setFeedback] = useState('')
  const [err, setErr] = useState('')

  const load = () => {
    Promise.all([
      api.get('/api/admin/users'),
      api.get('/api/admin/login-blocks'),
    ]).then(([uRes, bRes]) => {
      setUsers(uRes.data)
      setBlocks(bRes.data)
      setErr('')
    }).catch((e) => setErr(e.response?.data?.error || 'Could not load users.'))
  }
  useEffect(() => { load() }, [])

  const unblock = async (blockId) => {
    setFeedback('')
    setErr('')
    try {
      const { data } = await api.post(`/api/admin/login-blocks/${blockId}/unblock`)
      setFeedback(data.message)
      load()
      onChange?.()
    } catch (e) {
      setErr(e.response?.data?.error || 'Could not unblock user.')
    }
  }

  const sendNotify = async (userId) => {
    if (!notifyMsg.trim()) return
    setFeedback('')
    setErr('')
    try {
      await api.post(`/api/admin/notify/${userId}`, { title: 'Message from Admin', message: notifyMsg })
      setFeedback('Notification sent to user.')
      setNotifyMsg('')
      setNotifyTarget(null)
    } catch (e) {
      setErr(e.response?.data?.error || 'Could not send notification.')
    }
  }

  const filteredUsers = users?.filter((u) => {
    if (!search.trim()) return true
    const q = search.trim().toLowerCase()
    return u.username.toLowerCase().includes(q) || u.email.toLowerCase().includes(q)
  })

  return (
    <div className="flex-col gap-24">
      {feedback && <Alert type="success">{feedback}</Alert>}
      {err && <Alert type="danger">{err}</Alert>}

      {blocks && blocks.length > 0 && (
        <div className="card card-pad">
          <h3 style={{ fontSize: 15 }}>🚫 Login Blocked ({blocks.length})</h3>
          {blocks.map((b) => (
            <div key={b.id} className="flex-between mt-16" style={{ fontSize: 13.5, gap: 12, flexWrap: 'wrap' }}>
              <div>
                <span>{b.username} <span className="text-faint">({b.email})</span> — until {new Date(b.blocked_until).toLocaleString()}</span>
                {b.reason && <div className="text-sm text-dim">{b.reason}</div>}
              </div>
              <button className="btn btn-outline btn-sm" onClick={() => unblock(b.id)}>Unblock</button>
            </div>
          ))}
        </div>
      )}

      <div className="flex-between">
        <input
          type="search"
          className="search-input"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Filter users by username or email…"
        />
      </div>

      <div className="card table-scroll">
        <table className="data-table">
          <thead><tr><th>Username</th><th>Email</th><th>Role</th><th>Profile</th><th>Donations</th><th>Status</th><th>Joined</th><th></th></tr></thead>
          <tbody>
            {filteredUsers?.map((u) => (
              <tr key={u.id}>
                <td>{u.username}</td>
                <td className="text-sm text-dim">{u.email}</td>
                <td>{u.is_admin ? <span className="badge badge-neutral">Admin</span> : <span className="badge badge-neutral">User</span>}</td>
                <td>{u.profile_complete ? <span className="badge badge-verified">Complete</span> : <span className="badge badge-neutral">Partial</span>}</td>
                <td>{u.donation_count}</td>
                <td>{u.currently_blocked ? <span className="badge badge-danger">Blocked</span> : <span className="badge badge-verified">OK</span>}</td>
                <td className="text-sm text-dim">{new Date(u.created_at).toLocaleDateString()}</td>
                <td>
                  {notifyTarget === u.id ? (
                    <div className="flex gap-8">
                      <input style={{ width: 160, padding: '5px 8px', fontSize: 12.5, border: '1px solid var(--line)', borderRadius: 6 }}
                        value={notifyMsg} onChange={(e) => setNotifyMsg(e.target.value)} placeholder="Message…" />
                      <button className="btn btn-primary btn-sm" onClick={() => sendNotify(u.id)}>Send</button>
                      <button className="btn btn-outline btn-sm" onClick={() => { setNotifyTarget(null); setNotifyMsg('') }}>✕</button>
                    </div>
                  ) : (
                    <button className="btn btn-outline btn-sm" onClick={() => setNotifyTarget(u.id)}>Message</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function KeystrokeLogsTab() {
  const [rows, setRows] = useState(null)
  const [suspiciousOnly, setSuspiciousOnly] = useState(false)
  const [err, setErr] = useState('')

  useEffect(() => {
    api.get('/api/admin/keystroke-logs')
      .then(({ data }) => { setRows(data); setErr('') })
      .catch((e) => setErr(e.response?.data?.error || 'Could not load keystroke logs.'))
  }, [])

  const visible = rows ? (suspiciousOnly ? rows.filter((r) => r.is_suspicious) : rows) : null

  const statusBadge = (r) => {
    const st = r.match_status || (r.is_suspicious ? 'suspicious' : 'match')
    if (st === 'suspicious' || r.is_suspicious) return <span className="badge badge-danger">Suspicious</span>
    if (st === 'uncertain') return <span className="badge badge-pending">Uncertain</span>
    if (st === 'fallback') return <span className="badge badge-neutral">Fallback</span>
    if (st === 'auth_failed') return <span className="badge badge-danger">Auth Failed</span>
    if (st === 'enrolled') return <span className="badge badge-verified">Enrolled</span>
    return <span className="badge badge-verified">Match</span>
  }

  return (
    <div>
      {err && <Alert type="danger">{err}</Alert>}
      <div className="flex-between mb-16" style={{ gap: 12, flexWrap: 'wrap' }}>
        <p className="text-sm text-dim" style={{ margin: 0 }}>
          Each login/register attempt is verified with a SHA-256 proof-of-work before storage.
          Passwords and raw keystrokes are never stored — only aggregate timing metrics, outcome status, and the PoW hash.
        </p>
        <div className="flex gap-8">
          <button className={`btn btn-sm ${!suspiciousOnly ? 'btn-primary' : 'btn-outline'}`} onClick={() => setSuspiciousOnly(false)}>All Logs</button>
          <button className={`btn btn-sm ${suspiciousOnly ? 'btn-primary' : 'btn-outline'}`} onClick={() => setSuspiciousOnly(true)}>Suspicious Only</button>
        </div>
      </div>
      <div className="card table-scroll">
        <table className="data-table">
          <thead><tr><th>Time</th><th>User</th><th>Event</th><th>Keys</th><th>Dwell (ms)</th><th>Flight (ms)</th><th>Pauses / Typos / Long</th><th>Distance</th><th>Outcome</th><th>PoW Hash</th></tr></thead>
          <tbody>
            {visible?.map((r) => (
              <tr key={r.id}>
                <td className="text-sm text-dim">{new Date(r.created_at).toLocaleString()}</td>
                <td>{r.username || r.email_attempt}</td>
                <td><span className="badge badge-neutral">{r.event_type}</span></td>
                <td>{r.key_count}</td>
                <td className="mono">{r.avg_dwell_ms?.toFixed?.(1) ?? '—'}</td>
                <td className="mono">{r.avg_flight_ms?.toFixed?.(1) ?? '—'}</td>
                <td className="mono text-sm">{r.pause_count ?? 0} / {r.backspace_count ?? 0} / {r.long_press_count ?? 0}</td>
                <td className="mono">{r.distance_score?.toFixed?.(3) ?? '—'}</td>
                <td>{statusBadge(r)}</td>
                <td><span className="hash-chip"><span className="dot" />{r.pow_hash?.slice(0, 12)}…</span></td>
              </tr>
            ))}
            {visible?.length === 0 && (
              <tr><td colSpan={10} className="text-center text-faint" style={{ padding: 24 }}>No matching keystroke logs.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function BlockchainTab() {
  const [data, setData] = useState(null)
  const [err, setErr] = useState('')

  const load = () => {
    api.get('/api/admin/blockchain')
      .then(({ data }) => { setData(data); setErr('') })
      .catch((e) => setErr(e.response?.data?.error || 'Could not load blockchain telemetry.'))
  }
  useEffect(() => { load() }, [])

  if (err) return <Alert type="danger">{err}</Alert>
  if (!data) return <p className="text-dim">Loading…</p>

  return (
    <div className="flex-col gap-24">
      {!data.chain_stats.connected && (
        <Alert type="info">
          <div>
            <strong>Blockchain off-chain mode</strong> ({data.status_error || 'not connected'}). Set{' '}
            <code>BLOCKCHAIN_ENABLED=True</code> and configure your Alchemy Sepolia RPC URL, wallet key, and deployed{' '}
            <code>DonationStorage.sol</code> address in <code>backend/.env</code> to write live on-chain records.
          </div>
        </Alert>
      )}

      <div className="stat-strip">
        <div className="stat-cell"><div className="stat-num">{data.chain_stats.total || 0}</div><div className="stat-label">On-chain donations</div></div>
        <div className="stat-cell"><div className="stat-num">{data.chain_stats.suspicious || 0}</div><div className="stat-label">Flagged on-chain</div></div>
        <div className="stat-cell"><div className="stat-num">{data.wallet_balance ?? '—'}</div><div className="stat-label">Wallet balance (ETH)</div></div>
        <div className="stat-cell"><div className="stat-num">{data.chain_stats.block || '—'}</div><div className="stat-label">Latest block</div></div>
      </div>

      <div className="card card-pad flex-between" style={{ flexWrap: 'wrap', gap: 12 }}>
        <div>
          <h3 style={{ fontSize: 15 }}>Smart Contract</h3>
          <p className="text-sm text-dim mono mt-8" style={{ marginBottom: 4 }}>{data.contract_address || 'Not deployed yet'}</p>
          <p className="text-sm text-dim" style={{ margin: 0 }}>Network: {data.chain_stats.network || 'Sepolia Testnet (not connected)'}</p>
        </div>
        <button type="button" className="btn btn-outline btn-sm" onClick={load}>Refresh Chain State</button>
      </div>

      <div>
        <h3 style={{ fontSize: 16 }}>Database On-Chain Records ({data.db_donations.length})</h3>
        <div className="card table-scroll">
          <table className="data-table">
            <thead><tr><th>Donor</th><th>Campaign</th><th>Amount</th><th>Status</th><th>Tx Hash</th></tr></thead>
            <tbody>
              {data.db_donations.map((d) => (
                <tr key={d.id}>
                  <td>{d.donor_name}</td>
                  <td>{d.campaign_title}</td>
                  <td className="mono">{formatDonationAmount(d, null)}</td>
                  <td>{d.is_suspicious ? <span className="badge badge-pending">Suspicious</span> : <span className="badge badge-verified">Normal</span>}</td>
                  <td>
                    <a href={`${data.etherscan_base}${d.tx_hash}`} target="_blank" rel="noreferrer" className="hash-chip">
                      <span className="dot" />{d.tx_hash.slice(0, 16)}… ↗
                    </a>
                  </td>
                </tr>
              ))}
              {data.db_donations.length === 0 && (
                <tr><td colSpan={5} className="text-center text-faint" style={{ padding: 24 }}>No on-chain donations yet.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {data.chain_donations && data.chain_donations.length > 0 && (
        <div>
          <h3 style={{ fontSize: 16 }}>Smart Contract Ledger (`getAllDonations`) ({data.chain_donations.length})</h3>
          <div className="card table-scroll">
            <table className="data-table">
              <thead><tr><th>Tx ID</th><th>Campaign</th><th>Amount</th><th>ML Score</th><th>Status</th><th>Block Time</th></tr></thead>
              <tbody>
                {data.chain_donations.map((cd, idx) => (
                  <tr key={`${cd.transactionId}-${idx}`}>
                    <td className="mono">#{cd.transactionId}</td>
                    <td>{cd.campaign}</td>
                    <td className="mono">{formatDonationAmount(cd, null)}</td>
                    <td className="mono text-sm">{cd.fraudScore.toFixed(4)}</td>
                    <td>{cd.isSuspicious ? <span className="badge badge-pending">Suspicious</span> : <span className="badge badge-verified">Normal</span>}</td>
                    <td className="text-sm text-dim">{new Date(cd.timestamp * 1000).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
