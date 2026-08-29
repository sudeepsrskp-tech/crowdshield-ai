import { useEffect, useState } from 'react'
import api from '../api'
import CampaignCard from '../components/CampaignCard'

export default function Campaigns() {
  const [campaigns, setCampaigns] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api.get('/api/campaigns')
      .then(({ data }) => setCampaigns(data))
      .catch(() => setError('Could not load campaigns. Is the backend running?'))
  }, [])

  return (
    <div className="container page-pad">
      <div className="section-head">
        <div>
          <h2>Browse Campaigns</h2>
          <p>{campaigns ? `${campaigns.length} active campaign${campaigns.length === 1 ? '' : 's'}` : 'Loading…'}</p>
        </div>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}

      {campaigns && campaigns.length === 0 && (
        <div className="empty-state card">
          <div className="icon">📭</div>
          <p>No campaigns are live yet. Be the first to start one.</p>
        </div>
      )}

      <div className="grid-3">
        {campaigns?.map((c) => <CampaignCard key={c.id} campaign={c} />)}
      </div>
    </div>
  )
}
