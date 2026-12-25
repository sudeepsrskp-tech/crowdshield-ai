import { Link } from 'react-router-dom'
import { formatCampaignAmount } from '../utils/currency'

export default function CampaignCard({ campaign }) {
  const c = campaign
  const donationCount = Number(c.donation_count || 0)
  return (
    <Link to={`/campaigns/${c.id}`} className="card campaign-card">
      <div className="campaign-card-top">
        <div className="flex-between mb-16" style={{ marginBottom: 10 }}>
          {c.is_funded
            ? <span className="badge badge-neutral">Funded</span>
            : <span className="badge badge-verified">Active</span>}
          <span className="text-sm text-dim">{donationCount} donation{donationCount === 1 ? '' : 's'}</span>
        </div>
        <div className="campaign-title">{c.title}</div>
      </div>
      <div className="campaign-card-body">
        <div className="campaign-desc">{c.description}</div>
        <div>
          <div className="progress mb-16" style={{ marginBottom: 8 }}>
            <div className="progress-fill" style={{ width: `${c.progress}%` }} />
          </div>
          <div className="campaign-meta">
            <span className="mono">{formatCampaignAmount(c, 'current')} raised</span>
            <span>{c.progress}% of {formatCampaignAmount(c, 'goal')}</span>
          </div>
        </div>
        <div className="flex-between">
          <span className="campaign-creator">by {c.creator_name}</span>
          <span className="btn btn-primary btn-sm">View & Donate</span>
        </div>
      </div>
    </Link>
  )
}
