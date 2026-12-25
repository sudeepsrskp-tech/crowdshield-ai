import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import api from '../api'
import CampaignCard from '../components/CampaignCard'

export default function Campaigns() {
  const [campaigns, setCampaigns] = useState(null)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const [sort, setSort] = useState('newest')
  const [error, setError] = useState('')

  useEffect(() => {
    const timer = setTimeout(() => {
      const params = new URLSearchParams()
      if (query.trim()) params.set('q', query.trim())
      if (filter !== 'all') params.set('filter', filter)
      if (sort !== 'newest') params.set('sort', sort)
      const qs = params.toString()

      api.get(`/api/campaigns${qs ? `?${qs}` : ''}`)
        .then(({ data }) => {
          setCampaigns(data)
          setError('')
        })
        .catch(() => setError('Could not load campaigns. Is the backend running?'))
    }, query ? 200 : 0)
    return () => clearTimeout(timer)
  }, [query, filter, sort])

  return (
    <div className="container page-pad">
      <div className="section-head">
        <div>
          <h2>Browse Campaigns</h2>
          <p>{campaigns ? `${campaigns.length} campaign${campaigns.length === 1 ? '' : 's'} shown` : 'Loading…'}</p>
        </div>
        <Link to="/create-campaign" className="btn btn-primary btn-sm">+ Start a Campaign</Link>
      </div>

      <div className="filter-bar">
        <input
          type="search"
          className="search-input"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search campaigns by title, topic, or creator…"
        />
        <div className="flex gap-8" style={{ flexWrap: 'wrap', alignItems: 'center' }}>
          {['all', 'active', 'funded'].map((f) => (
            <button
              key={f}
              type="button"
              className={`btn btn-sm ${filter === f ? 'btn-primary' : 'btn-outline'}`}
              onClick={() => setFilter(f)}
            >
              {f === 'all' ? 'All' : f === 'active' ? 'Raising' : 'Funded'}
            </button>
          ))}
          <select className="select-pill" value={sort} onChange={(e) => setSort(e.target.value)}>
            <option value="newest">Newest</option>
            <option value="funded">Most Raised</option>
            <option value="goal">Closest to Goal</option>
          </select>
        </div>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}

      {campaigns && campaigns.length === 0 && (
        <div className="empty-state card">
          <div className="icon">📭</div>
          <p>{query || filter !== 'all' ? 'No campaigns match your current filters.' : 'No campaigns are live yet. Be the first to start one.'}</p>
        </div>
      )}

      <div className="grid-3">
        {campaigns?.map((c) => <CampaignCard key={c.id} campaign={c} />)}
      </div>
    </div>
  )
}
