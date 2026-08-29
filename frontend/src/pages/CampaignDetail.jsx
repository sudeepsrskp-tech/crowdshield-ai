import { useEffect, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import api from '../api'
import { useAuth } from '../context/AuthContext'
import Alert from '../components/Alert'

export default function CampaignDetail() {
  const { id } = useParams()
  const { user } = useAuth()
  const [campaign, setCampaign] = useState(null)
  const [donations, setDonations] = useState([])
  const [amount, setAmount] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')

  const load = () => {
    api.get(`/api/campaigns/${id}`).then(({ data }) => {
      setCampaign(data.campaign)
      setDonations(data.donations)
    }).catch(() => setError('Campaign not found.'))
  }

  useEffect(() => { load() }, [id])

  const donate = async (e) => {
    e.preventDefault()
    setError('')
    setResult(null)
    setBusy(true)
    try {
      const { data } = await api.post(`/api/campaigns/${id}/donate`, { amount: parseFloat(amount) })
      setResult(data)
      setAmount('')
      load()
    } catch (err) {
      setError(err.response?.data?.error || 'Donation failed. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  if (error && !campaign) return <div className="container page-pad"><Alert type="danger">{error}</Alert></div>
  if (!campaign) return <div className="container page-pad text-center text-dim">Loading…</div>

  return (
    <div className="container page-pad">
      <div className="grid-2" style={{ gridTemplateColumns: '1.5fr 1fr', alignItems: 'start' }}>
        {/* Left: campaign info + donation history */}
        <div>
          <span className={`badge ${campaign.is_funded ? 'badge-neutral' : 'badge-verified'}`}>
            {campaign.is_funded ? 'Funded' : 'Active Campaign'}
          </span>
          <h1 style={{ marginTop: 12 }}>{campaign.title}</h1>
          <p className="text-dim">by {campaign.creator_name} · {new Date(campaign.created_at).toLocaleDateString()}</p>
          <p style={{ marginTop: 18, lineHeight: 1.7 }}>{campaign.description}</p>

          <h3 className="mt-32" style={{ fontSize: 18 }}>Recent Donations ({donations.length})</h3>
          {donations.length === 0 && <p className="text-faint text-sm">No donations yet — be the first.</p>}
          <div className="ledger-stack mt-16">
            {donations.map((d) => (
              <div className="ledger-block" key={d.id}>
                <div className="ledger-block-left">
                  <div className={`ledger-icon ${d.is_suspicious ? 'pending' : ''}`}>
                    {d.is_suspicious ? '⚠' : '✓'}
                  </div>
                  <div>
                    <div className="ledger-title">{d.donor_name}</div>
                    <div className="ledger-sub">
                      {d.tx_hash ? `${d.tx_hash.slice(0, 18)}…` : 'off-chain'} · {new Date(d.donated_at).toLocaleString()}
                    </div>
                  </div>
                </div>
                <div className="ledger-amount">${d.amount.toLocaleString()}</div>
              </div>
            ))}
          </div>
        </div>

        {/* Right: donate card */}
        <div className="card card-pad" style={{ position: 'sticky', top: 92 }}>
          <div className="stat-num">${Number(campaign.current_amount).toLocaleString()}</div>
          <div className="text-sm text-dim mb-16">raised of ${Number(campaign.goal_amount).toLocaleString()} goal</div>
          <div className="progress mb-16"><div className="progress-fill" style={{ width: `${campaign.progress}%` }} /></div>
          <div className="text-sm text-dim mb-24">{campaign.progress}% funded · {donations.length} donation{donations.length === 1 ? '' : 's'}</div>

          {result && (
            <Alert type={result.is_suspicious ? 'warning' : 'success'}>
              {result.is_suspicious
                ? `Donation of $${amount || result.donation_id} flagged for review (ML score: ${result.anomaly_score.toFixed(3)}).`
                : `Thank you! Donation accepted (ML score: ${result.anomaly_score.toFixed(3)}).`}
              {result.blockchain.success && result.blockchain.tx_hash && (
                <div className="mt-8 text-sm">
                  🔗 Confirmed on-chain:{' '}
                  <a href={result.blockchain.etherscan_url} target="_blank" rel="noreferrer" style={{ textDecoration: 'underline' }}>
                    View on Etherscan ↗
                  </a>
                </div>
              )}
              {!result.blockchain.success && (
                <div className="mt-8 text-sm">Saved to database. Blockchain record pending ({result.blockchain.error || 'not configured'}).</div>
              )}
            </Alert>
          )}
          {error && <Alert type="danger">{error}</Alert>}

          {campaign.is_funded ? (
            <div className="alert alert-info">This campaign has reached its goal. Donations are now closed, but the campaign stays visible for transparency.</div>
          ) : !user ? (
            <div>
              <p className="text-sm text-dim mb-16">Sign in to donate to this campaign.</p>
              <Link to="/login" className="btn btn-primary btn-block">Log In to Donate</Link>
            </div>
          ) : (
            <form onSubmit={donate}>
              <div className="field">
                <label>Donation Amount ($)</label>
                <input type="number" min="1" step="0.01" required value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="e.g. 50" />
              </div>
              <button type="submit" className="btn btn-verified btn-block" disabled={busy}>
                {busy && <span className="spinner" />} {busy ? 'Processing…' : 'Donate Now'}
              </button>
              <div className="security-note">
                <span>🛡</span>
                <span>Every donation is screened by our ML fraud-detection model and recorded on the Ethereum blockchain for a tamper-proof record.</span>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  )
}
