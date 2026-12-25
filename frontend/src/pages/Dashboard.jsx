import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import api from '../api'
import { useAuth } from '../context/AuthContext'
import { useKeystroke } from '../hooks/useKeystroke'
import Alert from '../components/Alert'
import { formatInr, formatCampaignAmount, formatDonationAmount, toInr } from '../utils/currency'

const TABS = ['Overview', 'My Campaigns', 'My Donations', 'Notifications', 'Profile', 'Password']
const ETHERSCAN_BASE = 'https://sepolia.etherscan.io/tx/'

export default function Dashboard() {
  const { user, refreshUser } = useAuth()
  const location = useLocation()
  const queryTab = new URLSearchParams(location.search).get('tab')
  const requestedTab = TABS.includes(queryTab) ? queryTab : (TABS.includes(location.state?.tab) ? location.state.tab : 'Overview')
  const [tab, setTab] = useState(requestedTab)
  const [campaigns, setCampaigns] = useState([])
  const [donations, setDonations] = useState([])
  const [payments, setPayments] = useState([])
  const [isSandbox, setIsSandbox] = useState(false)
  const [notifications, setNotifications] = useState([])
  const [stats, setStats] = useState([])
  const [loadError, setLoadError] = useState('')
  const [justSubmitted, setJustSubmitted] = useState(Boolean(location.state?.justSubmitted))

  const loadAll = async () => {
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
      setCampaigns(cRes.data)
      setDonations(dRes.data)
      setPayments(pRes.data || [])
      setIsSandbox(Boolean(cfgRes.data?.sandbox))
      setNotifications(nRes.data)
      setStats(sRes.data)
    } catch (err) {
      setLoadError(err.response?.data?.error || 'Could not load all dashboard data.')
    }
  }

  useEffect(() => {
    if (TABS.includes(queryTab)) setTab(queryTab)
  }, [queryTab])

  useEffect(() => { loadAll() }, [])

  const totalDonated = donations
    .filter((d) => d.payment_status !== 'refunded')
    .reduce((s, d) => s + Number(d.amount_inr ?? toInr(d.amount, d.currency)), 0)
  const totalRaised = campaigns.reduce((s, c) => s + Number(c.current_amount_inr ?? toInr(c.current_amount, c.currency)), 0)
  const unreadCount = notifications.filter((n) => !n.is_read).length

  return (
    <div className="container page-pad">
      <div className="section-head">
        <div>
          <h2>Welcome back, {user?.username} 👋</h2>
          <p>Manage your campaigns, donations, and account security.</p>
        </div>
        <Link to="/create-campaign" className="btn btn-primary btn-sm">+ New Campaign</Link>
      </div>

      {justSubmitted && (
        <Alert type="success">
          <div>
            <strong>Campaign submitted for review!</strong> It will appear publicly once an administrator approves it.
            <button type="button" className="btn btn-ghost btn-sm" style={{ marginLeft: 8 }} onClick={() => setJustSubmitted(false)}>Dismiss</button>
          </div>
        </Alert>
      )}
      {!user?.profile_complete && (
        <Alert type="info">
          <div>
            Your profile details are incomplete.{' '}
            <button type="button" className="btn btn-outline btn-sm" style={{ marginLeft: 8 }} onClick={() => setTab('Profile')}>
              Complete Profile
            </button>
          </div>
        </Alert>
      )}
      {loadError && <Alert type="danger">{loadError}</Alert>}

      <div className="stat-strip mb-24">
        <div className="stat-cell"><div className="stat-num">{formatInr(totalDonated)}</div><div className="stat-label">Total donated</div></div>
        <div className="stat-cell"><div className="stat-num">{formatInr(totalRaised)}</div><div className="stat-label">Total raised</div></div>
        <div className="stat-cell"><div className="stat-num">{campaigns.length}</div><div className="stat-label">My campaigns</div></div>
        <div className="stat-cell"><div className="stat-num">{unreadCount}</div><div className="stat-label">Unread messages</div></div>
      </div>

      <div className="tabs">
        {TABS.map((t) => (
          <div key={t} className={`tab ${tab === t ? 'active' : ''}`} onClick={() => setTab(t)}>
            {t}{t === 'Notifications' && unreadCount > 0 ? ` (${unreadCount})` : ''}
          </div>
        ))}
      </div>

      {tab === 'Overview' && <OverviewTab campaigns={campaigns} donations={donations} notifications={notifications} stats={stats} />}
      {tab === 'My Campaigns' && <CampaignsTab campaigns={campaigns} reload={loadAll} />}
      {tab === 'My Donations' && <DonationsTab donations={donations} payments={payments} isSandbox={isSandbox} reload={loadAll} />}
      {tab === 'Notifications' && <NotificationsTab notifications={notifications} reload={loadAll} />}
      {tab === 'Profile' && <ProfileTab user={user} refreshUser={refreshUser} />}
      {tab === 'Password' && <PasswordTab />}
    </div>
  )
}

function OverviewTab({ campaigns, donations, notifications, stats }) {
  const urgent = notifications.filter((n) => n.type === 'danger' && !n.is_read)
  const maxAmt = stats.length ? Math.max(...stats.map((s) => s.amount), 1) : 1
  const verifiedCount = stats.filter((s) => !s.suspicious).length
  const onChainCount = stats.filter((s) => Boolean(s.tx_hash)).length

  return (
    <div className="flex-col gap-16">
      {urgent.map((n) => (
        <Alert key={n.id} type="danger">
          <strong>{n.title}</strong>
          <div className="mt-8">{n.message}</div>
        </Alert>
      ))}
      <div className="grid-2">
        <div className="card card-pad">
          <h3 style={{ fontSize: 16 }}>My Campaigns</h3>
          {campaigns.length === 0 && <p className="text-sm text-faint">No campaigns yet. <Link to="/create-campaign">Start one →</Link></p>}
          {campaigns.slice(0, 4).map((c) => (
            <div key={c.id} className="flex-between mt-16" style={{ fontSize: 14 }}>
              <Link to={`/campaigns/${c.id}`}>{c.title}</Link>
              <StatusBadge status={c.status} />
            </div>
          ))}
        </div>
        <div className="card card-pad">
          <h3 style={{ fontSize: 16 }}>Recent Donations</h3>
          {donations.length === 0 && <p className="text-sm text-faint">No donations yet. <Link to="/campaigns">Browse campaigns →</Link></p>}
          {donations.slice(0, 4).map((d) => (
            <div key={d.id} className="flex-between mt-16" style={{ fontSize: 14 }}>
              <Link to={`/campaigns/${d.campaign_id}`}>{d.campaign_title}</Link>
              <span className="mono">{formatDonationAmount(d, null)}</span>
            </div>
          ))}
        </div>
      </div>

      {stats.length > 0 && (
        <div className="card card-pad">
          <div className="flex-between" style={{ flexWrap: 'wrap', gap: 8 }}>
            <h3 style={{ fontSize: 16, margin: 0 }}>Donation Activity & ML Verification</h3>
            <span className="text-sm text-dim">
              {verifiedCount}/{stats.length} verified · {onChainCount} on-chain
            </span>
          </div>
          <div className="mt-16">
            {stats.slice(-6).map((s, idx) => (
              <div className="bar-row" key={idx}>
                <span className="text-sm text-dim mono">{s.date}</span>
                <div className="bar-track">
                  <div
                    className={`bar-fill ${s.suspicious ? 'flagged' : ''}`}
                    style={{ width: `${Math.max(6, Math.round((s.amount / maxAmt) * 100))}%` }}
                  />
                </div>
                <span className="mono text-sm" style={{ textAlign: 'right' }}>
                  {formatInr(s.amount, null)}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function StatusBadge({ status }) {
  const map = { pending: 'badge-pending', approved: 'badge-verified', rejected: 'badge-danger' }
  return <span className={`badge ${map[status] || 'badge-neutral'}`}>{status}</span>
}

function CampaignsTab({ campaigns, reload }) {
  const [editing, setEditing] = useState(null)
  const [form, setForm] = useState({ title: '', description: '', goal_amount: '' })
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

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
      setEditing(null)
      reload()
    } catch (error) {
      setErr(error.response?.data?.error || 'Could not update campaign.')
    } finally {
      setBusy(false)
    }
  }

  const removeCampaign = async (id) => {
    setErr('')
    setMsg('')
    try {
      const { data } = await api.delete(`/api/campaigns/${id}`)
      setMsg(data.message)
      reload()
    } catch (error) {
      setErr(error.response?.data?.error || 'Could not delete campaign.')
    }
  }

  if (campaigns.length === 0) {
    return <div className="empty-state card"><div className="icon">🚀</div><p>You haven't created a campaign yet.</p><Link to="/create-campaign" className="btn btn-primary mt-16">+ New Campaign</Link></div>
  }
  return (
    <div className="flex-col gap-16">
      {msg && <Alert type="success">{msg}</Alert>}
      {err && <Alert type="danger">{err}</Alert>}

      {editing && (
        <div className="card card-pad">
          <h3 style={{ fontSize: 16 }}>Edit & Resubmit Campaign</h3>
          <form onSubmit={saveEdit}>
            <div className="field"><label>Title</label><input required value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></div>
            <div className="field"><label>Description</label><textarea required value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
            <div className="field"><label>Goal (₹)</label><input type="number" min="100" max="10000000" required value={form.goal_amount} onChange={(e) => setForm({ ...form, goal_amount: e.target.value })} /></div>
            <div className="flex gap-8">
              <button className="btn btn-primary btn-sm" disabled={busy}>{busy ? 'Saving…' : 'Save & Resubmit'}</button>
              <button type="button" className="btn btn-outline btn-sm" onClick={() => setEditing(null)}>Cancel</button>
            </div>
          </form>
        </div>
      )}

      <div className="card table-scroll">
        <table className="data-table">
          <thead><tr><th>Title</th><th>Goal</th><th>Raised</th><th>Progress</th><th>Donations</th><th>Status</th><th>Actions</th></tr></thead>
          <tbody>
            {campaigns.map((c) => (
              <tr key={c.id}>
                <td>{c.title}</td>
                <td className="mono">{formatCampaignAmount(c, 'goal')}</td>
                <td className="mono">{formatCampaignAmount(c, 'current')}</td>
                <td>{c.progress}%</td>
                <td>{c.donation_count}</td>
                <td><StatusBadge status={c.status} /></td>
                <td>
                  <div className="flex gap-8">
                    <Link to={`/campaigns/${c.id}`} className="btn btn-outline btn-sm">View</Link>
                    {c.status !== 'approved' && (
                      <button type="button" className="btn btn-outline btn-sm" onClick={() => startEdit(c)}>Edit</button>
                    )}
                    {c.donation_count === 0 && (
                      <button type="button" className="btn btn-danger btn-sm" onClick={() => removeCampaign(c.id)}>Delete</button>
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

function DonationsTab({ donations, payments = [], isSandbox = false, reload }) {
  const [syncMsg, setSyncMsg] = useState('')
  const [syncErr, setSyncErr] = useState('')

  const syncPending = async (paymentId) => {
    setSyncMsg('')
    setSyncErr('')
    try {
      const { data } = await api.post(`/api/payments/${paymentId}/sync`)
      setSyncMsg(data.message || `Payment status: ${data.status || data.payment_status}`)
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
      setSyncMsg(data.message || 'Demo payment settled and verified.')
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
    return <div className="empty-state card"><div className="icon">💚</div><p>No donations yet.</p><Link to="/campaigns" className="btn btn-primary mt-16">Browse Campaigns</Link></div>
  }
  return (
    <div className="flex-col gap-16">
      {syncMsg && <Alert type="info">{syncMsg}</Alert>}
      {syncErr && <Alert type="danger">{syncErr}</Alert>}

      {donations.length > 0 && (
        <div className="card table-scroll">
          <table className="data-table">
            <thead><tr><th>Campaign</th><th>Amount</th><th>Method</th><th>Payment</th><th>ML Score</th><th>Review Status</th><th>Blockchain</th><th>Date</th></tr></thead>
            <tbody>
              {donations.map((d) => (
                <tr key={d.id}>
                  <td><Link to={`/campaigns/${d.campaign_id}`}>{d.campaign_title}</Link></td>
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
                    {d.tx_hash ? (
                      <a href={`${ETHERSCAN_BASE}${d.tx_hash}`} target="_blank" rel="noreferrer" className="hash-chip">
                        <span className="dot" />{d.tx_hash.slice(0, 14)}… ↗
                      </a>
                    ) : <span className="text-faint text-sm">off-chain</span>}
                  </td>
                  <td className="text-sm text-dim">{new Date(d.donated_at).toLocaleDateString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {payments.length > 0 && (
        <div className="card table-scroll">
          <div style={{ padding: '14px 16px', borderBottom: '1px solid var(--line)', fontWeight: 600 }}>
            Payment Gateway Transactions ({payments.length})
          </div>
          <table className="data-table">
            <thead><tr><th>Campaign</th><th>Amount</th><th>Method</th><th>Status</th><th>Order ID</th><th>Details</th><th>Date</th></tr></thead>
            <tbody>
              {payments.map((p) => (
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
      )}
    </div>
  )
}

function NotificationsTab({ notifications, reload }) {
  const [busy, setBusy] = useState(false)

  const markRead = async (id) => {
    await api.post(`/api/notifications/${id}/read`)
    reload()
  }

  const markAllRead = async () => {
    setBusy(true)
    try {
      await api.post('/api/notifications/read-all')
      reload()
    } finally {
      setBusy(false)
    }
  }

  if (notifications.length === 0) {
    return <div className="empty-state card"><div className="icon">🔔</div><p>No messages yet.</p></div>
  }
  const hasUnread = notifications.some((n) => !n.is_read)

  return (
    <div>
      {hasUnread && (
        <div className="flex-between mb-16">
          <span className="text-sm text-dim">Click any unread message to mark it read.</span>
          <button type="button" className="btn btn-outline btn-sm" disabled={busy} onClick={markAllRead}>
            {busy ? 'Marking…' : 'Mark all as read'}
          </button>
        </div>
      )}
      {notifications.map((n) => (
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

function ProfileTab({ user, refreshUser }) {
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
      setMsg(data.profile_complete ? 'Profile complete!' : 'Profile updated.')
    } catch (err) {
      setIsErr(true)
      setMsg(err.response?.data?.error || 'Could not update profile.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="card card-pad" style={{ maxWidth: 560 }}>
      <div className="flex-between mb-16">
        <h3 style={{ fontSize: 16, margin: 0 }}>My Profile</h3>
        {user?.profile_complete
          ? <span className="badge badge-verified">Complete</span>
          : <span className="badge badge-pending">Incomplete</span>}
      </div>
      <p className="text-sm text-dim mb-16">Update your details below.</p>
      {msg && <Alert type={isErr ? 'danger' : 'success'}>{msg}</Alert>}
      <form onSubmit={save}>
        <div className="field"><label>Username</label><input value={user?.username || ''} disabled /></div>
        <div className="field"><label>Email</label><input value={user?.email || ''} disabled /></div>
        <div className="field"><label>Full name *</label><input required value={form.full_name} onChange={update('full_name')} /></div>
        <div className="field"><label>Phone number *</label><input required value={form.phone} onChange={update('phone')} /></div>
        <div className="field"><label>Street address *</label><input required value={form.street_address} onChange={update('street_address')} /></div>
        <div className="grid-2">
          <div className="field"><label>City *</label><input required value={form.city} onChange={update('city')} /></div>
          <div className="field"><label>Country *</label><input required value={form.country} onChange={update('country')} /></div>
        </div>
        <div className="field"><label>Short bio (optional)</label><textarea value={form.bio} onChange={update('bio')} /></div>
        <button className="btn btn-primary" disabled={busy}>{busy ? 'Saving…' : 'Save Profile'}</button>
      </form>
    </div>
  )
}

function PasswordTab() {
  const keystroke = useKeystroke()
  const [form, setForm] = useState({ current_password: '', new_password: '', confirm: '' })
  const [msg, setMsg] = useState('')
  const [isErr, setIsErr] = useState(false)
  const [busy, setBusy] = useState(false)

  const update = (k) => (e) => {
    const val = e.target.value
    setForm({ ...form, [k]: val })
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
      setMsg('Password updated successfully. Your keystroke baseline has been updated.')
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
    <div className="card card-pad" style={{ maxWidth: 440 }}>
      <h3 style={{ fontSize: 16 }}>Change Password</h3>
      {msg && <Alert type={isErr ? 'danger' : 'success'}>{msg}</Alert>}
      <form onSubmit={save}>
        <div className="field"><label>Current password</label><input type="password" required value={form.current_password} onChange={update('current_password')} /></div>
        <div className="field">
          <label>New password</label>
          <input type="password" required minLength={6} value={form.new_password} onChange={update('new_password')} {...keystroke.bind()} />
          <div className="field-hint">Type naturally — your new password typing rhythm updates your login baseline.</div>
        </div>
        <div className="field"><label>Confirm new password</label><input type="password" required value={form.confirm} onChange={update('confirm')} /></div>
        <button className="btn btn-primary" disabled={busy}>{busy ? 'Updating…' : 'Update Password'}</button>
      </form>
    </div>
  )
}
