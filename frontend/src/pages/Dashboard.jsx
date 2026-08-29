import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import api from '../api'
import { useAuth } from '../context/AuthContext'
import Alert from '../components/Alert'

const TABS = ['Overview', 'My Campaigns', 'My Donations', 'Notifications', 'Profile', 'Password']

export default function Dashboard() {
  const { user, refreshUser } = useAuth()
  const [tab, setTab] = useState('Overview')
  const [campaigns, setCampaigns] = useState([])
  const [donations, setDonations] = useState([])
  const [notifications, setNotifications] = useState([])

  const loadAll = () => {
    api.get('/api/campaigns/mine').then(({ data }) => setCampaigns(data))
    api.get('/api/donations/mine').then(({ data }) => setDonations(data))
    api.get('/api/notifications').then(({ data }) => setNotifications(data))
  }

  useEffect(() => { loadAll() }, [])

  const totalDonated = donations.reduce((s, d) => s + d.amount, 0)
  const totalRaised = campaigns.reduce((s, c) => s + c.current_amount, 0)
  const unreadCount = notifications.filter((n) => !n.is_read).length

  return (
    <div className="container page-pad">
      <div className="section-head">
        <div>
          <h2>Welcome back, {user?.username} 👋</h2>
          <p>Manage your campaigns, donations, and account security.</p>
        </div>
      </div>

      <div className="stat-strip mb-24">
        <div className="stat-cell"><div className="stat-num">${totalDonated.toLocaleString()}</div><div className="stat-label">Total donated</div></div>
        <div className="stat-cell"><div className="stat-num">${totalRaised.toLocaleString()}</div><div className="stat-label">Total raised</div></div>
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

      {tab === 'Overview' && <OverviewTab campaigns={campaigns} donations={donations} notifications={notifications} />}
      {tab === 'My Campaigns' && <CampaignsTab campaigns={campaigns} />}
      {tab === 'My Donations' && <DonationsTab donations={donations} />}
      {tab === 'Notifications' && <NotificationsTab notifications={notifications} reload={loadAll} />}
      {tab === 'Profile' && <ProfileTab user={user} refreshUser={refreshUser} />}
      {tab === 'Password' && <PasswordTab />}
    </div>
  )
}

function OverviewTab({ campaigns, donations, notifications }) {
  const urgent = notifications.filter((n) => n.type === 'danger' && !n.is_read)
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
              <span>{c.title}</span>
              <StatusBadge status={c.status} />
            </div>
          ))}
        </div>
        <div className="card card-pad">
          <h3 style={{ fontSize: 16 }}>Recent Donations</h3>
          {donations.length === 0 && <p className="text-sm text-faint">No donations yet. <Link to="/campaigns">Browse campaigns →</Link></p>}
          {donations.slice(0, 4).map((d) => (
            <div key={d.id} className="flex-between mt-16" style={{ fontSize: 14 }}>
              <span>{d.campaign_title}</span>
              <span className="mono">${d.amount.toLocaleString()}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

function StatusBadge({ status }) {
  const map = { pending: 'badge-pending', approved: 'badge-verified', rejected: 'badge-danger' }
  return <span className={`badge ${map[status] || 'badge-neutral'}`}>{status}</span>
}

function CampaignsTab({ campaigns }) {
  if (campaigns.length === 0) {
    return <div className="empty-state card"><div className="icon">🚀</div><p>You haven't created a campaign yet.</p><Link to="/create-campaign" className="btn btn-primary mt-16">+ New Campaign</Link></div>
  }
  return (
    <div className="card table-scroll">
      <table className="data-table">
        <thead><tr><th>Title</th><th>Goal</th><th>Raised</th><th>Progress</th><th>Donations</th><th>Status</th><th></th></tr></thead>
        <tbody>
          {campaigns.map((c) => (
            <tr key={c.id}>
              <td>{c.title}</td>
              <td className="mono">${c.goal_amount.toLocaleString()}</td>
              <td className="mono">${c.current_amount.toLocaleString()}</td>
              <td>{c.progress}%</td>
              <td>{c.donation_count}</td>
              <td><StatusBadge status={c.status} /></td>
              <td>{c.status === 'approved' && <Link to={`/campaigns/${c.id}`} className="btn btn-outline btn-sm">View</Link>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function DonationsTab({ donations }) {
  if (donations.length === 0) {
    return <div className="empty-state card"><div className="icon">💚</div><p>No donations yet.</p><Link to="/campaigns" className="btn btn-primary mt-16">Browse Campaigns</Link></div>
  }
  return (
    <div className="card table-scroll">
      <table className="data-table">
        <thead><tr><th>Campaign</th><th>Amount</th><th>Status</th><th>Blockchain</th><th>Date</th></tr></thead>
        <tbody>
          {donations.map((d) => (
            <tr key={d.id}>
              <td><Link to={`/campaigns/${d.campaign_id}`}>{d.campaign_title}</Link></td>
              <td className="mono">${d.amount.toLocaleString()}</td>
              <td>{d.is_suspicious ? <span className="badge badge-pending">Flagged</span> : <span className="badge badge-verified">Normal</span>}</td>
              <td>{d.tx_hash ? <span className="hash-chip"><span className="dot" />{d.tx_hash.slice(0, 14)}…</span> : <span className="text-faint text-sm">off-chain</span>}</td>
              <td className="text-sm text-dim">{new Date(d.donated_at).toLocaleDateString()}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function NotificationsTab({ notifications, reload }) {
  const markRead = async (id) => {
    await api.post(`/api/notifications/${id}/read`)
    reload()
  }
  if (notifications.length === 0) {
    return <div className="empty-state card"><div className="icon">🔔</div><p>No messages yet.</p></div>
  }
  return (
    <div>
      {notifications.map((n) => (
        <div key={n.id} className={`notif-card ${n.type}`} onClick={() => !n.is_read && markRead(n.id)} style={{ cursor: n.is_read ? 'default' : 'pointer' }}>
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
  const [busy, setBusy] = useState(false)

  const update = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  const save = async (e) => {
    e.preventDefault()
    setBusy(true)
    setMsg('')
    try {
      const { data } = await api.put('/api/auth/profile', form)
      await refreshUser()
      setMsg(data.profile_complete ? 'Profile complete — you can now create campaigns and donate.' : 'Profile updated.')
    } catch (err) {
      setMsg(err.response?.data?.error || 'Could not update profile.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="card card-pad" style={{ maxWidth: 560 }}>
      <h3 style={{ fontSize: 16 }}>My Profile</h3>
      <p className="text-sm text-dim mb-16">Update your details below.</p>
      {msg && <Alert type={msg.includes('Could not') ? 'danger' : 'success'}>{msg}</Alert>}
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
  const [form, setForm] = useState({ current_password: '', new_password: '', confirm: '' })
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)

  const update = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  const save = async (e) => {
    e.preventDefault()
    setMsg('')
    if (form.new_password !== form.confirm) return setMsg('New passwords do not match.')
    setBusy(true)
    try {
      await api.put('/api/auth/password', { current_password: form.current_password, new_password: form.new_password })
      setMsg('Password updated successfully.')
      setForm({ current_password: '', new_password: '', confirm: '' })
    } catch (err) {
      setMsg(err.response?.data?.error || 'Could not update password.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="card card-pad" style={{ maxWidth: 440 }}>
      <h3 style={{ fontSize: 16 }}>Change Password</h3>
      {msg && <Alert type={msg.includes('successfully') ? 'success' : 'danger'}>{msg}</Alert>}
      <form onSubmit={save}>
        <div className="field"><label>Current password</label><input type="password" required value={form.current_password} onChange={update('current_password')} /></div>
        <div className="field"><label>New password</label><input type="password" required minLength={6} value={form.new_password} onChange={update('new_password')} /></div>
        <div className="field"><label>Confirm new password</label><input type="password" required value={form.confirm} onChange={update('confirm')} /></div>
        <button className="btn btn-primary" disabled={busy}>{busy ? 'Updating…' : 'Update Password'}</button>
      </form>
    </div>
  )
}
