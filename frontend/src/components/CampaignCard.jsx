import { Link } from 'react-router-dom'

export default function CampaignCard({ campaign }) {
  const c = campaign
  return (
    <Link to={`/campaigns/${c.id}`} className="card campaign-card">
      <div className="campaign-card-top">
        <div className="flex-between mb-16" style={{ marginBottom: 10 }}>
          <span className="badge badge-verified">Campaign</span>
          {c.is_funded && <span className="badge badge-neutral">Funded</span>}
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
            <span className="mono">${Number(c.current_amount).toLocaleString()} raised</span>
            <span>{c.progress}% of ${Number(c.goal_amount).toLocaleString()}</span>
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
