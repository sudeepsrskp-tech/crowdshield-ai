import { useEffect, useState } from 'react'
import api from '../api'
import Alert from '../components/Alert'

const TABS = ['Overview', 'Pending Campaigns', 'All Campaigns', 'Donations', 'Users & Blocks', 'Keystroke / PoW Logs', 'Blockchain Panel']

export default function AdminPanel() {
  const [tab, setTab] = useState('Overview')
  const [stats, setStats] = useState(null)

  const loadStats = () => api.get('/api/admin/stats').then(({ data }) => setStats(data))
  useEffect(() => { loadStats() }, [])

  return (
    <div className="container page-pad">
      <div className="section-head">
        <div>
          <h2>⚡ Admin Panel</h2>
          <p>Campaign approval, fraud monitoring, users, and blockchain verification — all in one place.</p>
        </div>
      </div>

      {stats && (
        <div className="stat-strip mb-24">
          <div className="stat-cell"><div className="stat-num">{stats.total_donations}</div><div className="stat-label">Total transactions</div></div>
          <div className="stat-cell"><div className="stat-num">{stats.suspicious_count}</div><div className="stat-label">ML flagged</div></div>
          <div className="stat-cell"><div className="stat-num">${Number(stats.total_amount).toLocaleString()}</div><div className="stat-label">Total volume</div></div>
          <div className="stat-cell"><div className="stat-num">{stats.blockchain_count}</div><div className="stat-label">On blockchain</div></div>
          <div className="stat-cell"><div className="stat-num">{stats.pending_campaigns}</div><div className="stat-label">Pending campaigns</div></div>
          <div className="stat-cell"><div className="stat-num">{stats.currently_blocked_users}</div><div className="stat-label">Blocked logins</div></div>
        </div>
      )}

      <div className="tabs">
        {TABS.map((t) => <div key={t} className={`tab ${tab === t ? 'active' : ''}`} onClick={() => setTab(t)}>{t}</div>)}
      </div>

      {tab === 'Overview' && stats && <OverviewTab stats={stats} />}
      {tab === 'Pending Campaigns' && <CampaignsReviewTab statusFilter="pending" onChange={loadStats} />}
      {tab === 'All Campaigns' && <AllCampaignsTab onChange={loadStats} />}
      {tab === 'Donations' && <DonationsTab />}
      {tab === 'Users & Blocks' && <UsersTab />}
      {tab === 'Keystroke / PoW Logs' && <KeystrokeLogsTab />}
      {tab === 'Blockchain Panel' && <BlockchainTab />}
    </div>
  )
}

function OverviewTab({ stats }) {
  const fraudRate = stats.total_donations > 0 ? ((stats.suspicious_count / stats.total_donations) * 100).toFixed(1) : 0
  return (
    <div className="card card-pad">
      <h3 style={{ fontSize: 16 }}>Fraud Detection Rate</h3>
      <div className="progress mt-16" style={{ height: 10 }}>
        <div className="progress-fill" style={{ width: `${fraudRate}%`, background: 'linear-gradient(90deg,#E2A63B,#c23b3d)' }} />
      </div>
      <p className="text-sm text-dim mt-8">{fraudRate}% of transactions flagged suspicious by the ML anomaly detector.</p>
      <p className="text-sm text-dim mt-16">Average donation: ${Number(stats.avg_amount).toFixed(2)}</p>
    </div>
  )
}

function CampaignsReviewTab({ statusFilter, onChange }) {
  const [rows, setRows] = useState(null)
  const load = () => api.get(`/api/admin/campaigns?status=${statusFilter}`).then(({ data }) => setRows(data))
  useEffect(() => { load() }, [])

  const act = async (id, action) => {
    await api.post(`/api/admin/campaigns/${id}/${action}`)
    load()
    onChange?.()
  }

  if (rows && rows.length === 0) return <div className="empty-state card"><div className="icon">✅</div><p>No pending campaigns. All caught up.</p></div>
  return (
    <div className="card table-scroll">
      <table className="data-table">
        <thead><tr><th>Title</th><th>Creator</th><th>Goal</th><th>Submitted</th><th>Actions</th></tr></thead>
        <tbody>
          {rows?.map((c) => (
            <tr key={c.id}>
              <td>{c.title}</td>
              <td>{c.creator_name}</td>
              <td className="mono">${c.goal_amount.toLocaleString()}</td>
              <td className="text-sm text-dim">{new Date(c.created_at).toLocaleDateString()}</td>
              <td className="flex gap-8">
                <button className="btn btn-verified btn-sm" onClick={() => act(c.id, 'approve')}>Approve</button>
                <button className="btn btn-danger btn-sm" onClick={() => act(c.id, 'reject')}>Reject</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function AllCampaignsTab({ onChange }) {
  const [rows, setRows] = useState(null)
  const load = () => api.get('/api/admin/campaigns').then(({ data }) => setRows(data))
  useEffect(() => { load() }, [])

  const toggleActive = async (id) => {
    await api.post(`/api/admin/campaigns/${id}/toggle-active`)
    load()
    onChange?.()
  }

  const badgeMap = { pending: 'badge-pending', approved: 'badge-verified', rejected: 'badge-danger' }

  return (
    <div className="card table-scroll">
      <table className="data-table">
        <thead><tr><th>Title</th><th>Creator</th><th>Goal</th><th>Raised</th><th>Status</th><th>Active</th><th></th></tr></thead>
        <tbody>
          {rows?.map((c) => (
            <tr key={c.id}>
              <td>{c.title}</td>
              <td>{c.creator_name}</td>
              <td className="mono">${c.goal_amount.toLocaleString()}</td>
              <td className="mono">${c.current_amount.toLocaleString()}</td>
              <td><span className={`badge ${badgeMap[c.status]}`}>{c.status}</span></td>
              <td>{c.is_active ? <span className="badge badge-verified">Active</span> : <span className="badge badge-neutral">Inactive</span>}</td>
              <td><button className="btn btn-outline btn-sm" onClick={() => toggleActive(c.id)}>Toggle</button></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function DonationsTab() {
  const [showSuspicious, setShowSuspicious] = useState(false)
  const [rows, setRows] = useState(null)

  useEffect(() => {
    api.get(`/api/admin/donations${showSuspicious ? '?suspicious=true' : ''}`).then(({ data }) => setRows(data))
  }, [showSuspicious])

  return (
    <div>
      <div className="flex gap-8 mb-16">
        <button className={`btn btn-sm ${!showSuspicious ? 'btn-primary' : 'btn-outline'}`} onClick={() => setShowSuspicious(false)}>All Donations</button>
        <button className={`btn btn-sm ${showSuspicious ? 'btn-primary' : 'btn-outline'}`} onClick={() => setShowSuspicious(true)}>ML-Flagged Only</button>
      </div>
      <div className="card table-scroll">
        <table className="data-table">
          <thead><tr><th>Donor</th><th>Campaign</th><th>Amount</th><th>ML Score</th><th>Status</th><th>Date</th><th>Chain</th></tr></thead>
          <tbody>
            {rows?.map((d) => (
              <tr key={d.id}>
                <td>{d.donor_name}</td>
                <td>{d.campaign_title}</td>
                <td className="mono">${d.amount.toLocaleString()}</td>
                <td className="mono text-sm">{d.anomaly_score?.toFixed?.(3) ?? '—'}</td>
                <td>{d.is_suspicious ? <span className="badge badge-pending">Suspicious</span> : <span className="badge badge-verified">Normal</span>}</td>
                <td className="text-sm text-dim">{new Date(d.donated_at).toLocaleDateString()}</td>
                <td>{d.tx_hash ? <span className="hash-chip"><span className="dot" />tx</span> : <span className="text-faint text-sm">—</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function UsersTab() {
  const [users, setUsers] = useState(null)
  const [blocks, setBlocks] = useState(null)
  const [notifyTarget, setNotifyTarget] = useState(null)
  const [notifyMsg, setNotifyMsg] = useState('')

  const load = () => {
    api.get('/api/admin/users').then(({ data }) => setUsers(data))
    api.get('/api/admin/login-blocks').then(({ data }) => setBlocks(data))
  }
  useEffect(() => { load() }, [])

  const unblock = async (blockId) => {
    await api.post(`/api/admin/login-blocks/${blockId}/unblock`)
    load()
  }

  const sendNotify = async (userId) => {
    if (!notifyMsg.trim()) return
    await api.post(`/api/admin/notify/${userId}`, { title: 'Message from Admin', message: notifyMsg })
    setNotifyMsg('')
    setNotifyTarget(null)
  }

  return (
    <div className="flex-col gap-24">
      {blocks && blocks.length > 0 && (
        <div className="card card-pad">
          <h3 style={{ fontSize: 15 }}>🚫 Login Blocked ({blocks.length})</h3>
          {blocks.map((b) => (
            <div key={b.id} className="flex-between mt-16" style={{ fontSize: 13.5 }}>
              <span>{b.username} <span className="text-faint">({b.email})</span> — until {new Date(b.blocked_until).toLocaleString()}</span>
              <button className="btn btn-outline btn-sm" onClick={() => unblock(b.id)}>Unblock</button>
            </div>
          ))}
        </div>
      )}

      <div className="card table-scroll">
        <table className="data-table">
          <thead><tr><th>Username</th><th>Email</th><th>Role</th><th>Donations</th><th>Status</th><th>Joined</th><th></th></tr></thead>
          <tbody>
            {users?.map((u) => (
              <tr key={u.id}>
                <td>{u.username}</td>
                <td className="text-sm text-dim">{u.email}</td>
                <td>{u.is_admin ? <span className="badge badge-neutral">Admin</span> : <span className="badge badge-neutral">User</span>}</td>
                <td>{u.donation_count}</td>
                <td>{u.currently_blocked ? <span className="badge badge-danger">Blocked</span> : <span className="badge badge-verified">OK</span>}</td>
                <td className="text-sm text-dim">{new Date(u.created_at).toLocaleDateString()}</td>
                <td>
                  {notifyTarget === u.id ? (
                    <div className="flex gap-8">
                      <input style={{ width: 160, padding: '5px 8px', fontSize: 12.5, border: '1px solid var(--line)', borderRadius: 6 }}
                        value={notifyMsg} onChange={(e) => setNotifyMsg(e.target.value)} placeholder="Message…" />
                      <button className="btn btn-primary btn-sm" onClick={() => sendNotify(u.id)}>Send</button>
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
  useEffect(() => { api.get('/api/admin/keystroke-logs').then(({ data }) => setRows(data)) }, [])

  return (
    <div>
      <p className="text-sm text-dim mb-16">
        Each login/register attempt is verified with a SHA-256 proof-of-work before storage.
        Password characters are never logged — only key timing and the resulting PoW hash.
      </p>
      <div className="card table-scroll">
        <table className="data-table">
          <thead><tr><th>Time</th><th>User</th><th>Event</th><th>Keys</th><th>Dwell (ms)</th><th>Flight (ms)</th><th>Distance</th><th>Status</th><th>PoW Hash</th></tr></thead>
          <tbody>
            {rows?.map((r) => (
              <tr key={r.id}>
                <td className="text-sm text-dim">{new Date(r.created_at).toLocaleString()}</td>
                <td>{r.username || r.email_attempt}</td>
                <td><span className="badge badge-neutral">{r.event_type}</span></td>
                <td>{r.key_count}</td>
                <td className="mono">{r.avg_dwell_ms?.toFixed?.(1) ?? '—'}</td>
                <td className="mono">{r.avg_flight_ms?.toFixed?.(1) ?? '—'}</td>
                <td className="mono">{r.distance_score?.toFixed?.(3) ?? '—'}</td>
                <td>{r.is_suspicious ? <span className="badge badge-danger">Suspicious</span> : <span className="badge badge-verified">Normal</span>}</td>
                <td><span className="hash-chip"><span className="dot" />{r.pow_hash?.slice(0, 12)}…</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function BlockchainTab() {
  const [data, setData] = useState(null)
  useEffect(() => { api.get('/api/admin/blockchain').then(({ data }) => setData(data)) }, [])

  if (!data) return <p className="text-dim">Loading…</p>

  return (
    <div className="flex-col gap-24">
      {!data.chain_stats.connected && (
        <Alert type="info">
          Blockchain is not currently connected — set BLOCKCHAIN_ENABLED=True and fill in
          your Alchemy RPC URL, wallet, and deployed contract address in the backend .env file.
          The app runs completely fine without it; donations just won't get an on-chain hash.
        </Alert>
      )}

      <div className="stat-strip">
        <div className="stat-cell"><div className="stat-num">{data.chain_stats.total || 0}</div><div className="stat-label">On-chain donations</div></div>
        <div className="stat-cell"><div className="stat-num">{data.chain_stats.suspicious || 0}</div><div className="stat-label">Flagged on-chain</div></div>
        <div className="stat-cell"><div className="stat-num">{data.wallet_balance ?? '—'}</div><div className="stat-label">Wallet balance (ETH)</div></div>
        <div className="stat-cell"><div className="stat-num">{data.chain_stats.block || '—'}</div><div className="stat-label">Latest block</div></div>
      </div>

      <div className="card card-pad">
        <h3 style={{ fontSize: 15 }}>Smart Contract</h3>
        <p className="text-sm text-dim mono mt-8">{data.contract_address || 'Not deployed yet'}</p>
        <p className="text-sm text-dim">Network: {data.chain_stats.network || 'Sepolia Testnet (not connected)'}</p>
      </div>

      <div className="card table-scroll">
        <table className="data-table">
          <thead><tr><th>Donor</th><th>Campaign</th><th>Amount</th><th>Status</th><th>Tx Hash</th></tr></thead>
          <tbody>
            {data.db_donations.map((d) => (
              <tr key={d.id}>
                <td>{d.donor_name}</td>
                <td>{d.campaign_title}</td>
                <td className="mono">${d.amount.toLocaleString()}</td>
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
  )
}
