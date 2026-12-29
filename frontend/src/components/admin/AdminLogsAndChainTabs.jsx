import { useCallback, useEffect, useState } from 'react'
import api from '../../api'
import Alert from '../Alert'
import { EmptyState, ErrorState } from '../StateView'
import { ConfirmModal } from '../ui/ConfirmModal'
import { GlassCard } from '../ui/GlassCard'
import { HashChip } from '../ui/HashChip'
import { PaginationBar } from '../ui/PaginationBar'
import { SkeletonTable } from '../ui/Skeleton'
import { StatMetricCard } from '../ui/StatMetricCard'
import { formatDonationAmount } from '../../utils/currency'

const PAGE_SIZE = 8

export function UsersTab({ onChange, showToast }) {
  const [users, setUsers] = useState(null)
  const [blocks, setBlocks] = useState(null)
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [notifyTarget, setNotifyTarget] = useState(null)
  const [notifyMsg, setNotifyMsg] = useState('')
  const [unblockTarget, setUnblockTarget] = useState(null)
  const [unblocking, setUnblocking] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [err, setErr] = useState('')

  const load = useCallback(() => {
    Promise.all([
      api.get('/api/admin/users'),
      api.get('/api/admin/login-blocks'),
    ]).then(([uRes, bRes]) => {
      setUsers(uRes.data || [])
      setBlocks(bRes.data || [])
      setErr('')
    }).catch((e) => setErr(e.response?.data?.error || 'Could not load users.'))
  }, [])

  useEffect(() => { load() }, [load])
  useEffect(() => { setPage(1) }, [search])

  const confirmUnblock = async () => {
    if (!unblockTarget) return
    setUnblocking(true)
    setFeedback('')
    setErr('')
    try {
      const { data } = await api.post(`/api/admin/login-blocks/${unblockTarget.id}/unblock`)
      setFeedback(data.message)
      showToast?.({ type: 'success', title: 'Account unblocked', message: data.message })
      setUnblockTarget(null)
      load()
      onChange?.()
    } catch (e) {
      setErr(e.response?.data?.error || 'Could not unblock user.')
      setUnblockTarget(null)
    } finally {
      setUnblocking(false)
    }
  }

  const sendNotify = async (userId) => {
    if (!notifyMsg.trim()) return
    setFeedback('')
    setErr('')
    try {
      await api.post(`/api/admin/notify/${userId}`, { title: 'Message from Admin', message: notifyMsg })
      setFeedback('Notification sent to user.')
      showToast?.({ type: 'success', title: 'Message delivered', message: 'User notification recorded.' })
      setNotifyMsg('')
      setNotifyTarget(null)
    } catch (e) {
      setErr(e.response?.data?.error || 'Could not send notification.')
    }
  }

  const filteredUsers = (users || []).filter((u) => {
    if (!search.trim()) return true
    const q = search.trim().toLowerCase()
    return u.username.toLowerCase().includes(q) || u.email.toLowerCase().includes(q)
  })
  const visibleUsers = filteredUsers.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)

  if (err && !users) return <ErrorState message={err} onRetry={load} />
  if (!users) return <SkeletonTable rows={4} columns={6} />

  return (
    <div className="flex-col gap-24">
      {feedback && <Alert type="success">{feedback}</Alert>}
      {err && <Alert type="danger">{err}</Alert>}

      {blocks && blocks.length > 0 && (
        <GlassCard
          title={`Blocked Accounts (${blocks.length})`}
          subtitle="Explicit administrator authorization is required to clear active login lockouts early."
          badge={<span className="badge badge-danger">Active Blocks</span>}
        >
          {blocks.map((b) => (
            <div key={b.id} className="flex-between mt-16" style={{ fontSize: 13.5, gap: 12, flexWrap: 'wrap' }}>
              <div>
                <strong style={{ color: 'var(--ink)' }}>{b.username}</strong>{' '}
                <span className="text-dim">({b.email})</span> — until {new Date(b.blocked_until).toLocaleString()}
                {b.reason && <div className="text-sm text-faint mt-8">{b.reason}</div>}
              </div>
              <button type="button" className="btn btn-outline btn-sm" onClick={() => setUnblockTarget(b)}>
                Unblock
              </button>
            </div>
          ))}
        </GlassCard>
      )}

      <div className="flex-between gap-12" style={{ flexWrap: 'wrap' }}>
        <input
          type="search"
          aria-label="Filter users"
          className="search-input"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Filter users by username or email…"
        />
        <span className="text-sm text-dim mono">{filteredUsers.length} account{filteredUsers.length === 1 ? '' : 's'}</span>
      </div>

      <div className="glass-card table-scroll">
        <table className="data-table">
          <thead><tr><th>Username</th><th>Email</th><th>Role</th><th>Profile</th><th>Donations</th><th>Status</th><th>Joined</th><th>Actions</th></tr></thead>
          <tbody>
            {visibleUsers.map((u) => (
              <tr key={u.id}>
                <td style={{ fontWeight: 600, color: 'var(--ink)' }}>{u.username}</td>
                <td className="text-sm text-dim">{u.email}</td>
                <td>{u.is_admin ? <span className="badge badge-violet">Admin</span> : <span className="badge badge-neutral">User</span>}</td>
                <td>{u.profile_complete ? <span className="badge badge-verified">Complete</span> : <span className="badge badge-neutral">Partial</span>}</td>
                <td className="mono">{u.donation_count}</td>
                <td>{u.currently_blocked ? <span className="badge badge-danger">Blocked</span> : <span className="badge badge-verified">OK</span>}</td>
                <td className="text-sm text-dim">{new Date(u.created_at).toLocaleDateString()}</td>
                <td>
                  {notifyTarget === u.id ? (
                    <div className="flex gap-8" style={{ alignItems: 'center' }}>
                      <input
                        style={{ width: 170, padding: '6px 9px', fontSize: 12.5, border: '1px solid var(--line-strong)', borderRadius: 8, background: 'var(--surface-2)', color: 'var(--ink)' }}
                        value={notifyMsg}
                        onChange={(e) => setNotifyMsg(e.target.value)}
                        placeholder="Message…"
                      />
                      <button type="button" className="btn btn-primary btn-sm" onClick={() => sendNotify(u.id)}>Send</button>
                      <button type="button" className="btn btn-outline btn-sm" onClick={() => { setNotifyTarget(null); setNotifyMsg('') }}>✕</button>
                    </div>
                  ) : (
                    <button type="button" className="btn btn-outline btn-sm" onClick={() => setNotifyTarget(u.id)}>Message</button>
                  )}
                </td>
              </tr>
            ))}
            {filteredUsers.length === 0 && (
              <tr><td colSpan={8} className="text-center text-faint" style={{ padding: 24 }}>No matching accounts found.</td></tr>
            )}
          </tbody>
        </table>
      </div>

      <PaginationBar page={page} pageSize={PAGE_SIZE} totalItems={filteredUsers.length} onPageChange={setPage} />

      <ConfirmModal
        open={Boolean(unblockTarget)}
        title="Unblock User Account"
        message={`Allow ${unblockTarget?.username || 'this user'} (${unblockTarget?.email || ''}) to attempt sign-in again?`}
        confirmLabel="Unblock Account"
        tone="violet"
        busy={unblocking}
        onConfirm={confirmUnblock}
        onCancel={() => setUnblockTarget(null)}
      />
    </div>
  )
}

export function KeystrokeLogsTab() {
  const [rows, setRows] = useState(null)
  const [suspiciousOnly, setSuspiciousOnly] = useState(false)
  const [page, setPage] = useState(1)
  const [err, setErr] = useState('')

  const load = useCallback(() => {
    api.get('/api/admin/keystroke-logs')
      .then(({ data }) => { setRows(data || []); setErr('') })
      .catch((e) => setErr(e.response?.data?.error || 'Could not load keystroke logs.'))
  }, [])

  useEffect(() => { load() }, [load])
  useEffect(() => { setPage(1) }, [suspiciousOnly])

  if (err && !rows) return <ErrorState message={err} onRetry={load} />
  if (!rows) return <SkeletonTable rows={4} columns={7} />

  const filtered = suspiciousOnly ? rows.filter((r) => r.is_suspicious) : rows
  const visible = filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)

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
    <div className="flex-col gap-16">
      {err && <Alert type="danger">{err}</Alert>}
      <div className="flex-between gap-12" style={{ flexWrap: 'wrap' }}>
        <p className="text-sm text-dim" style={{ margin: 0 }}>
          Passwords and raw keystrokes are never stored — only timing statistics, outcome status, and SHA-256 Proof-of-Work hash.
        </p>
        <div className="flex gap-8">
          <button type="button" className={`btn btn-sm ${!suspiciousOnly ? 'btn-primary' : 'btn-outline'}`} onClick={() => setSuspiciousOnly(false)}>All Logs</button>
          <button type="button" className={`btn btn-sm ${suspiciousOnly ? 'btn-primary' : 'btn-outline'}`} onClick={() => setSuspiciousOnly(true)}>Suspicious Only</button>
        </div>
      </div>
      <div className="glass-card table-scroll">
        <table className="data-table">
          <thead><tr><th>Time</th><th>User</th><th>Event</th><th>Keys</th><th>Dwell (ms)</th><th>Flight (ms)</th><th>Pauses / Typos / Long</th><th>Distance</th><th>Outcome</th><th>PoW Hash</th></tr></thead>
          <tbody>
            {visible.map((r) => (
              <tr key={r.id}>
                <td className="text-sm text-dim">{new Date(r.created_at).toLocaleString()}</td>
                <td style={{ color: 'var(--ink)' }}>{r.username || r.email_attempt}</td>
                <td><span className="badge badge-neutral">{r.event_type}</span></td>
                <td className="mono">{r.key_count}</td>
                <td className="mono">{r.avg_dwell_ms?.toFixed?.(1) ?? '—'}</td>
                <td className="mono">{r.avg_flight_ms?.toFixed?.(1) ?? '—'}</td>
                <td className="mono text-sm">{r.pause_count ?? 0} / {r.backspace_count ?? 0} / {r.long_press_count ?? 0}</td>
                <td className="mono">{r.distance_score?.toFixed?.(3) ?? '—'}</td>
                <td>{statusBadge(r)}</td>
                <td><HashChip hash={r.pow_hash || ''} prefixLength={8} suffixLength={4} /></td>
              </tr>
            ))}
            {filtered.length === 0 && (
              <tr><td colSpan={10} className="text-center text-faint" style={{ padding: 24 }}>No matching keystroke logs.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      <PaginationBar page={page} pageSize={PAGE_SIZE} totalItems={filtered.length} onPageChange={setPage} />
    </div>
  )
}

export function BlockchainTab() {
  const [data, setData] = useState(null)
  const [err, setErr] = useState('')

  const load = useCallback(() => {
    api.get('/api/admin/blockchain')
      .then(({ data }) => { setData(data); setErr('') })
      .catch((e) => setErr(e.response?.data?.error || 'Could not load blockchain telemetry.'))
  }, [])

  useEffect(() => { load() }, [load])

  if (err) return <ErrorState message={err} onRetry={load} />
  if (!data) return <SkeletonTable rows={4} columns={5} />

  return (
    <div className="flex-col gap-24">
      {!data.chain_stats?.connected && (
        <Alert type="info">
          <div>
            <strong>Blockchain off-chain mode</strong> ({data.status_error || 'not connected'}). Set{' '}
            <code>BLOCKCHAIN_ENABLED=True</code> and configure your Alchemy Sepolia RPC URL, wallet key, and deployed{' '}
            <code>DonationStorage.sol</code> address in <code>backend/.env</code> to write live on-chain records.
          </div>
        </Alert>
      )}

      <div className="grid-4">
        <StatMetricCard label="On-Chain Donations" value={data.chain_stats?.total || 0} tone="verified" icon="⛓" />
        <StatMetricCard label="Flagged On-Chain" value={data.chain_stats?.suspicious || 0} tone="pending" icon="⚠" />
        <StatMetricCard label="Wallet Balance (ETH)" value={data.wallet_balance ?? '—'} tone="cyan" icon="◈" />
        <StatMetricCard label="Latest Block" value={data.chain_stats?.block || '—'} tone="violet" icon="#" />
      </div>

      <GlassCard
        title="Smart Contract Reference"
        subtitle={`Network: ${data.chain_stats?.network || 'Sepolia Testnet (not connected)'}`}
        headerAction={<button type="button" className="btn btn-outline btn-sm" onClick={load}>Refresh Chain State</button>}
      >
        <HashChip hash={data.contract_address || ''} prefixLength={14} suffixLength={6} status={data.chain_stats?.connected ? 'verified' : 'neutral'} />
      </GlassCard>

      <div>
        <h3 style={{ fontSize: 16 }}>Database On-Chain Records ({data.db_donations.length})</h3>
        {data.db_donations.length === 0 ? (
          <EmptyState icon="⛓" title="No on-chain donations yet" message="Confirmed Sepolia transaction hashes appear here when Ethereum integration is enabled." />
        ) : (
          <div className="glass-card table-scroll">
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
                      <HashChip
                        hash={d.tx_hash || ''}
                        href={d.tx_hash ? `${data.etherscan_base}${d.tx_hash}` : undefined}
                        status={d.is_suspicious ? 'pending' : 'verified'}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {data.chain_donations && data.chain_donations.length > 0 && (
        <div>
          <h3 style={{ fontSize: 16 }}>Smart Contract Ledger (`getAllDonations`) ({data.chain_donations.length})</h3>
          <div className="glass-card table-scroll">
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
