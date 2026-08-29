import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import api from '../api'
import CampaignCard from '../components/CampaignCard'

const HOW_IT_WORKS = [
  { title: 'Register & verify profile', desc: 'Create an account and complete your profile before you can launch a campaign or donate.' },
  { title: 'Submit a campaign', desc: 'Describe your project and set a funding goal.' },
  { title: 'Admin review', desc: 'An administrator checks every campaign before it goes live.' },
  { title: 'Donate securely', desc: 'Contributions are analyzed in real time and recorded on-chain.' },
  { title: 'ML anomaly detection', desc: 'An Isolation Forest model screens every donation for suspicious patterns.' },
  { title: 'Blockchain confirmation', desc: 'Accepted donations get a permanent, tamper-proof transaction hash.' },
  { title: 'Admin oversight', desc: 'Flagged activity is queued for administrator review, not silently blocked.' },
  { title: 'Goal reached', desc: 'Donations close automatically once a campaign hits its target — the page stays visible for transparency.' },
]

export default function Home() {
  const [campaigns, setCampaigns] = useState([])
  const [chainStatus, setChainStatus] = useState(null)

  useEffect(() => {
    api.get('/api/campaigns').then((r) => setCampaigns(r.data.slice(0, 3)))
    api.get('/api/blockchain-status').then((r) => setChainStatus(r.data)).catch(() => {})
  }, [])

  return (
    <>
      <section className="hero">
        <div className="container hero-grid">
          <div>
            <div className="eyebrow">✓ AI · Blockchain · Biometric Security</div>
            <h1>Fund ideas with a paper trail nobody can quietly edit.</h1>
            <p className="lead">
              Every donation is screened by a machine-learning fraud model, written to an
              Ethereum ledger, and every login is checked against how you actually type —
              not just what you type.
            </p>
            <div className="hero-actions">
              <Link to="/campaigns" className="btn btn-primary">Explore Campaigns</Link>
              <Link to="/register" className="btn btn-outline">Get Started Free</Link>
            </div>

            <div className="stat-strip mt-32">
              <div className="stat-cell">
                <div className="stat-num">99%</div>
                <div className="stat-label">Fraud detection coverage</div>
              </div>
              <div className="stat-cell">
                <div className="stat-num">&lt;1s</div>
                <div className="stat-label">Real-time ML analysis</div>
              </div>
              <div className="stat-cell">
                <div className="stat-num">{chainStatus?.connected ? 'Live' : 'Ready'}</div>
                <div className="stat-label">Sepolia blockchain link</div>
              </div>
            </div>
          </div>

          <div className="ledger-stack">
            <div className="ledger-block">
              <div className="ledger-block-left">
                <div className="ledger-icon">✓</div>
                <div>
                  <div className="ledger-title">Donation confirmed</div>
                  <div className="ledger-sub">0x9f21…c4a8</div>
                </div>
              </div>
              <div className="ledger-amount">$250.00</div>
            </div>
            <div className="ledger-block">
              <div className="ledger-block-left">
                <div className="ledger-icon">✓</div>
                <div>
                  <div className="ledger-title">Keystroke match verified</div>
                  <div className="ledger-sub">distance 0.41 · ok</div>
                </div>
              </div>
              <div className="ledger-amount mono" style={{ color: 'var(--verified)' }}>PASS</div>
            </div>
            <div className="ledger-block">
              <div className="ledger-block-left">
                <div className="ledger-icon pending">◑</div>
                <div>
                  <div className="ledger-title">Admin reviewing campaign</div>
                  <div className="ledger-sub">pending approval</div>
                </div>
              </div>
              <div className="badge badge-pending">Pending</div>
            </div>
            <div className="ledger-block">
              <div className="ledger-block-left">
                <div className="ledger-icon">✓</div>
                <div>
                  <div className="ledger-title">Goal reached — donations closed</div>
                  <div className="ledger-sub">campaign stays visible</div>
                </div>
              </div>
              <div className="ledger-amount">100%</div>
            </div>
          </div>
        </div>
      </section>

      <section className="container page-pad" style={{ paddingTop: 0 }}>
        <div className="section-head">
          <div>
            <h2>How our crowdfunding system works</h2>
            <p>Eight checkpoints between an idea and a confirmed donation.</p>
          </div>
        </div>
        <div className="grid-3" style={{ gridTemplateColumns: 'repeat(4, 1fr)' }}>
          {HOW_IT_WORKS.map((s, i) => (
            <div className="card card-pad" key={i}>
              <div className="mono text-faint text-sm mb-16">{String(i + 1).padStart(2, '0')}</div>
              <div style={{ fontWeight: 600, marginBottom: 6 }}>{s.title}</div>
              <div className="text-sm text-dim">{s.desc}</div>
            </div>
          ))}
        </div>
      </section>

      {campaigns.length > 0 && (
        <section className="container page-pad" style={{ paddingTop: 0 }}>
          <div className="section-head">
            <div>
              <h2>Featured campaigns</h2>
              <p>Live, admin-approved projects raising funds right now.</p>
            </div>
            <Link to="/campaigns" className="btn btn-outline btn-sm">See all campaigns</Link>
          </div>
          <div className="grid-3">
            {campaigns.map((c) => <CampaignCard key={c.id} campaign={c} />)}
          </div>
        </section>
      )}
    </>
  )
}
