import { Link } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { CampaignDeleteButton } from './CampaignDeleteControl'
import { getCampaignMedia } from '../utils/campaignMedia'
import { formatCampaignAmount } from '../utils/currency'

export default function CampaignCard({ campaign, onDeleteAction }) {
  const c = campaign
  const auth = useAuth()
  const user = auth?.user || null
  const donationCount = Number(c.donation_count || 0)
  const progress = Math.max(0, Math.min(100, Number(c.progress || 0)))
  const media = getCampaignMedia(c)

  return (
    <Link to={`/campaigns/${c.id}`} className="glass-card glass-card-interactive campaign-card">
      <div className="campaign-media-wrap">
        <img
          src={media.src}
          alt={media.alt}
          loading="lazy"
          className="campaign-media-img"
        />
        <div className="campaign-media-overlay">
          {c.is_funded
            ? <span className="badge badge-pending" style={{ background: '#FCF6E9' }}>Funded</span>
            : <span className="badge badge-verified" style={{ background: 'rgba(255, 255, 255, 0.94)' }}>Active</span>}
          <span className="badge badge-neutral" style={{ background: 'rgba(255, 255, 255, 0.92)' }}>{media.category}</span>
        </div>
      </div>
      <div className="campaign-card-top">
        <div className="flex-between mb-8" style={{ marginBottom: 8 }}>
          <span className="text-sm text-dim">by <strong style={{ color: 'var(--ink)' }}>{c.creator_name}</strong></span>
          <span className="text-sm text-dim mono">{donationCount} donation{donationCount === 1 ? '' : 's'}</span>
        </div>
        <div className="campaign-title">{c.title}</div>
      </div>
      <div className="campaign-card-body">
        <div className="campaign-desc">{c.description}</div>
        <div>
          <div className="progress mb-16" style={{ marginBottom: 8 }}>
            <div className="progress-fill" style={{ width: `${progress}%` }} />
          </div>
          <div className="campaign-meta">
            <span className="mono" style={{ color: 'var(--forest)', fontWeight: 700 }}>
              {formatCampaignAmount(c, 'current')} raised
            </span>
            <span className="mono">{progress}% of {formatCampaignAmount(c, 'goal')}</span>
          </div>
        </div>
        <div className="flex-between gap-8" style={{ marginTop: 'auto', paddingTop: 6, flexWrap: 'wrap', borderTop: '1px solid var(--line)' }}>
          <span className="text-sm text-dim">Transparent INR tracking</span>
          <div className="flex gap-8" style={{ alignItems: 'center' }}>
            {onDeleteAction && (
              <CampaignDeleteButton
                campaign={c}
                user={user}
                onTrigger={onDeleteAction}
              />
            )}
            <span className="btn btn-primary btn-sm">View &amp; Donate →</span>
          </div>
        </div>
      </div>
    </Link>
  )
}
