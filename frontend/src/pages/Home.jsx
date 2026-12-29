import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import api from '../api'
import { useAuth } from '../context/AuthContext'
import CampaignCard from '../components/CampaignCard'
import { EmptyState, ErrorState, LoadingState } from '../components/StateView'
import { GlassCard, StatMetricCard } from '../components/ui'
import { formatInr, toInr } from '../utils/currency'

const WALKTHROUGH_STAGES = [
  {
    id: 'payment',
    icon: '✓',
    tone: 'verified',
    title: 'Server-Verified INR Checkout',
    sub: 'HMAC Signature · UPI / Card / Sandbox',
    badge: 'INR Verified',
    badgeCls: 'badge-verified',
    summary:
      'Orders are created server-side in INR paise and verified with HMAC signatures or webhooks before a donation is ever credited.',
    flow: 'Browser Checkout -> Backend Order API -> HMAC Verify -> Ledger Write',
  },
  {
    id: 'keystroke',
    icon: '⌨',
    tone: 'verified',
    title: 'Keystroke Behavioral Check',
    sub: 'Dwell, flight & pauses · SHA-256 PoW',
    badge: 'Biometric',
    badgeCls: 'badge-cyan',
    summary:
      'Login rhythm supplements passwords without logging raw characters. Ordinary typos trigger safe fallback or retry rather than unfair lockouts.',
    flow: 'Password Timing -> Encrypted Profile Distance -> Pass / Retry / 6h Block',
  },
  {
    id: 'ml',
    icon: '◐',
    tone: 'pending',
    title: 'ML + Donor Graph Screening',
    sub: 'Isolation Forest + Reason Codes',
    badge: 'Human Triage',
    badgeCls: 'badge-pending',
    summary:
      'Donation amounts, velocity, and contributor concentration produce transparent reason codes for human review — never automatic proof of fraud.',
    flow: 'Donation Event -> Isolation Forest + Graph -> Reason Codes -> Review Queue',
  },
  {
    id: 'chain',
    icon: '⛓',
    tone: 'verified',
    title: 'Sepolia Ledger & AI Investigation',
    sub: 'Immutable Tx Receipt · LangGraph Gate',
    badge: 'Auditable',
    badgeCls: 'badge-violet',
    summary:
      'Accepted donations can anchor an Ethereum Sepolia hash while read-only LangGraph workflows assemble OCR and RAG evidence for admin sign-off.',
    flow: 'Verified Donation -> Sepolia Event / Off-Chain Record -> Human Decision',
  },
]

const HOW_IT_WORKS = [
  { title: 'Register & keystroke baseline', desc: 'Create an account, record your typing security baseline with SHA-256 proof-of-work, and complete your profile.' },
  { title: 'Submit a campaign & proofs', desc: 'Propose a fundraising goal in INR and prepare verifiable project documentation.' },
  { title: 'Admin approval gate', desc: 'An administrator reviews every campaign before public donors can contribute.' },
  { title: 'Verified INR checkout', desc: 'UPI, card, netbanking, wallet, or Demo Sandbox orders are verified server-side via HMAC signatures.' },
  { title: 'Isolation Forest & graph check', desc: 'Behavioral signals and reason codes screen donations in real time for administrator triage.' },
  { title: 'Blockchain confirmation', desc: 'Confirmed transactions record an immutable Sepolia hash when Ethereum integration is enabled.' },
  { title: 'AI investigation support', desc: 'Administrators inspect OCR findings, citation-verified RAG chunks, and read-only LangGraph briefs.' },
  { title: 'Transparent goal closure', desc: 'Donations close automatically once the target is reached while keeping full history visible.' },
]

export default function Home() {
  const auth = useAuth()
  const user = auth?.user || null

  const [campaigns, setCampaigns] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [chainStatus, setChainStatus] = useState(null)
  const [selectedStageId, setSelectedStageId] = useState('payment')
  const [selectedStep, setSelectedStep] = useState(0)
  const [reloadTick, setReloadTick] = useState(0)

  useEffect(() => {
    let active = true
    setLoading(true)

    Promise.allSettled([
      api.get('/api/campaigns'),
      api.get('/api/blockchain-status'),
    ]).then(([campRes, chainRes]) => {
      if (!active) return
      if (campRes.status === 'fulfilled') {
        const rows = Array.isArray(campRes.value.data) ? campRes.value.data : []
        setCampaigns(rows)
        setError('')
      } else {
        setCampaigns([])
        setError(campRes.reason?.response?.data?.error || 'Could not load live campaigns right now.')
      }

      if (chainRes.status === 'fulfilled') {
        setChainStatus(chainRes.value.data)
      } else {
        setChainStatus(null)
      }
      setLoading(false)
    })

    return () => {
      active = false
    }
  }, [reloadTick])

  const totalRaisedInr = campaigns.reduce(
    (sum, c) => sum + Number(c.current_amount_inr ?? toInr(c.current_amount, c.currency)),
    0,
  )
  const totalDonations = campaigns.reduce(
    (sum, c) => sum + Number(c.donation_count || 0),
    0,
  )
  const featured = campaigns.slice(0, 3)

  const chainLabel = chainStatus?.connected
    ? 'Live · Sepolia'
    : chainStatus?.enabled
      ? 'Configured'
      : 'Off-Chain Ready'
  const chainHelper = chainStatus?.connected && chainStatus?.block
    ? `Block #${chainStatus.block} · ${chainStatus.total_txns || 0} txns`
    : 'Sepolia link ready when enabled'

  const activeStage = WALKTHROUGH_STAGES.find((s) => s.id === selectedStageId) || WALKTHROUGH_STAGES[0]
  const activeCheckpoint = HOW_IT_WORKS[selectedStep] || HOW_IT_WORKS[0]

  return (
    <>
      <section className="hero">
        <div className="container hero-grid">
          <div>
            <div className="eyebrow">AI Screening · Sepolia Ledger · Keystroke Biometrics</div>
            <h1>Fund Real Projects with Verifiable Trust.</h1>
            <p className="lead">
              CrowdShield AI protects donors and creators with server-verified INR payments,
              Isolation Forest anomaly signals, keystroke login defense, and Ethereum Sepolia receipts.
            </p>
            <div className="hero-actions">
              <Link to="/campaigns" className="btn btn-primary">Explore Campaigns →</Link>
              <Link to={user ? '/create-campaign' : '/register'} className="btn btn-outline">
                {user ? 'Start a Campaign' : 'Get Started Free'}
              </Link>
              <a href="#security-pipeline" className="btn btn-ghost">
                How Verification Works ↓
              </a>
            </div>
          </div>

          <GlassCard
            title="Verification Architecture"
            subtitle="Human-centered impact protected by four layers of fintech verification"
            badge={<span className="badge badge-verified">Walkthrough</span>}
            padded
          >
            <div className="hero-impact-photo">
              <img
                src="/images/campaigns/education.jpg"
                alt="Students learning in a community classroom supported through CrowdShield verified funding"
              />
            </div>
            <div className="ledger-stack" role="tablist" aria-label="Architecture layers">
              {WALKTHROUGH_STAGES.map((stage) => {
                const isSelected = stage.id === selectedStageId
                return (
                  <button
                    key={stage.id}
                    type="button"
                    role="tab"
                    aria-selected={isSelected}
                    className="ledger-block"
                    onClick={() => setSelectedStageId(stage.id)}
                    style={{
                      width: '100%',
                      textAlign: 'left',
                      cursor: 'pointer',
                      borderColor: isSelected ? 'var(--forest)' : undefined,
                      background: isSelected ? 'var(--sage)' : undefined,
                    }}
                  >
                    <div className="ledger-block-left">
                      <div className={`ledger-icon ${stage.tone === 'pending' ? 'pending' : ''}`}>
                        {stage.icon}
                      </div>
                      <div>
                        <div className="ledger-title">{stage.title}</div>
                        <div className="ledger-sub">{stage.sub}</div>
                      </div>
                    </div>
                    <span className={`badge ${stage.badgeCls}`}>{stage.badge}</span>
                  </button>
                )
              })}
            </div>

            <div className="security-note" style={{ marginTop: 14 }}>
              <div>
                <div className="text-sm" style={{ fontWeight: 700, color: 'var(--ink)' }}>
                  {activeStage.title}
                </div>
                <p className="text-sm text-dim" style={{ margin: '4px 0 8px' }}>
                  {activeStage.summary}
                </p>
                <div className="mono text-sm" style={{ color: 'var(--forest)', fontSize: 12, fontWeight: 600 }}>
                  {activeStage.flow}
                </div>
              </div>
            </div>
          </GlassCard>
        </div>

        <div className="container mt-32">
          <div className="grid-4">
            <StatMetricCard
              label="Approved Campaigns"
              value={loading ? '—' : campaigns.length}
              numericTarget={!loading && !error ? campaigns.length : undefined}
              helper={error ? 'Backend unavailable' : 'Live admin-verified projects'}
              tone="violet"
              icon="◈"
            />
            <StatMetricCard
              label="INR Funds Tracked"
              value={loading ? '—' : formatInr(totalRaisedInr, 0)}
              numericTarget={!loading && !error ? totalRaisedInr : undefined}
              formatValue={(n) => formatInr(n, 0)}
              helper="Includes explicit historical conversions"
              tone="cyan"
              icon="₹"
            />
            <StatMetricCard
              label="Paid Donations"
              value={loading ? '—' : totalDonations}
              numericTarget={!loading && !error ? totalDonations : undefined}
              helper="Server HMAC & webhook verified"
              tone="verified"
              icon="✓"
            />
            <StatMetricCard
              label="Blockchain Status"
              value={chainLabel}
              helper={chainHelper}
              delta={chainStatus?.connected ? 'Connected' : 'Ready'}
              tone={chainStatus?.connected ? 'verified' : 'neutral'}
              icon="⛓"
            />
          </div>
        </div>
      </section>

      <section className="container page-pad" style={{ paddingTop: 0 }}>
        <div className="section-head">
          <div>
            <h2>Four Connected Platform Experiences</h2>
            <p>Purpose-built workspaces for donors, campaign creators, admins, and AI investigators.</p>
          </div>
        </div>
        <div className="grid-2">
          <GlassCard
            title="Donor Discovery & Checkout"
            badge={<span className="badge badge-verified">INR Ready</span>}
            interactive
            headerAction={<Link to="/campaigns" className="btn btn-outline btn-sm">Explore →</Link>}
          >
            <p className="text-sm text-dim" style={{ margin: 0 }}>
              Search approved campaigns, inspect live donation ledgers and Sepolia links, and donate with UPI, card, netbanking, wallet, or ₹0 Demo Sandbox.
            </p>
          </GlassCard>

          <GlassCard
            title="Creator Studio & Security"
            badge={<span className="badge badge-cyan">Creators</span>}
            interactive
            headerAction={<Link to={user ? '/dashboard' : '/register'} className="btn btn-outline btn-sm">Open →</Link>}
          >
            <p className="text-sm text-dim" style={{ margin: 0 }}>
              Track fundraising velocity, manage campaign submissions after profile verification, review donor activity charts, and maintain your typing baseline.
            </p>
          </GlassCard>

          <GlassCard
            title="Admin Oversight Command"
            badge={<span className="badge badge-pending">Human Gate</span>}
            interactive
            headerAction={<Link to={user?.is_admin ? '/admin' : '/login'} className="btn btn-outline btn-sm">{user?.is_admin ? 'Open →' : 'Admin Sign In'}</Link>}
          >
            <p className="text-sm text-dim" style={{ margin: 0 }}>
              Approve campaigns, review ML reason codes, reconcile or refund payments, inspect SHA-256 keystroke logs, and explicitly unblock locked accounts.
            </p>
          </GlassCard>

          <GlassCard
            title="AI Intelligence Centre"
            badge={<span className="badge badge-violet">LangGraph + RAG</span>}
            interactive
            headerAction={<Link to={user?.is_admin ? '/admin/investigations' : '/login'} className="btn btn-outline btn-sm">{user?.is_admin ? 'Launch →' : 'Restricted'}</Link>}
          >
            <p className="text-sm text-dim" style={{ margin: 0 }}>
              Combine NetworkX donor-graph checks, document OCR findings, citation-verified RAG search, and read-only LangGraph investigation briefs requiring human sign-off.
            </p>
          </GlassCard>
        </div>
      </section>

      <section id="security-pipeline" className="container page-pad" style={{ paddingTop: 0 }}>
        <div className="section-head">
          <div>
            <h2>How CrowdShield Verifies Every Rupee</h2>
            <p>Eight transparent checkpoints from account creation to goal completion. Select a checkpoint to inspect details.</p>
          </div>
        </div>
        <div className="grid-4">
          {HOW_IT_WORKS.map((step, i) => {
            const active = selectedStep === i
            return (
              <button
                key={step.title}
                type="button"
                className={`glass-card card-pad ${active ? '' : 'glass-card-interactive'}`}
                onClick={() => setSelectedStep(i)}
                aria-pressed={active}
                style={{
                  textAlign: 'left',
                  cursor: 'pointer',
                  borderColor: active ? 'var(--forest)' : undefined,
                  background: active ? 'var(--sage)' : undefined,
                }}
              >
                <div className="flex-between mb-16">
                  <span className="mono text-sm" style={{ color: active ? 'var(--cyan-2)' : 'var(--text-faint)', fontWeight: 700 }}>
                    {String(i + 1).padStart(2, '0')}
                  </span>
                  {active && <span className="badge badge-violet">Selected</span>}
                </div>
                <div style={{ fontWeight: 700, marginBottom: 6, color: 'var(--ink)' }}>{step.title}</div>
                <div className="text-sm text-dim">{step.desc}</div>
              </button>
            )
          })}
        </div>
        <div className="security-note mt-16">
          <span className="badge badge-cyan">Step {String(selectedStep + 1).padStart(2, '0')}</span>
          <div>
            <strong style={{ color: 'var(--ink)' }}>{activeCheckpoint.title}:</strong>{' '}
            <span>{activeCheckpoint.desc}</span>
          </div>
        </div>
      </section>

      <section className="container page-pad" style={{ paddingTop: 0 }}>
        <div className="section-head">
          <div>
            <h2>Featured Live Campaigns</h2>
            <p>Approved fundraising projects open for verified INR support.</p>
          </div>
          <Link to="/campaigns" className="btn btn-outline btn-sm">See All Campaigns →</Link>
        </div>

        {loading && <LoadingState variant="skeleton" message="Loading approved campaigns…" />}

        {!loading && error && (
          <ErrorState message={error} onRetry={() => setReloadTick((n) => n + 1)} />
        )}

        {!loading && !error && featured.length === 0 && (
          <EmptyState
            icon="🚀"
            title="No approved campaigns live yet"
            message="Once a creator submits a campaign and an administrator approves it, it appears here automatically."
            action={<Link to={user ? '/create-campaign' : '/register'} className="btn btn-primary btn-sm">Start a Campaign</Link>}
          />
        )}

        {!loading && !error && featured.length > 0 && (
          <div className="grid-3">
            {featured.map((c) => <CampaignCard key={c.id} campaign={c} />)}
          </div>
        )}
      </section>
    </>
  )
}
