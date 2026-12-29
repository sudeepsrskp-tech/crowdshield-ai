import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import Alert from '../components/Alert'
import CampaignCard from '../components/CampaignCard'
import { CampaignDeleteModal } from '../components/CampaignDeleteControl'
import { EmptyState, ErrorState, LoadingState } from '../components/StateView'
import { GlassCard } from '../components/ui/GlassCard'
import { PaginationBar } from '../components/ui/PaginationBar'
import { StatMetricCard } from '../components/ui/StatMetricCard'
import { useToast } from '../components/ui/ToastProvider'
import { useCampaignDelete } from '../hooks/useCampaignDelete'
import { extractApiError, listCampaigns } from '../services/campaignService'
import { formatInr, toInr } from '../utils/currency'

const PAGE_SIZE = 9

export default function Campaigns() {
  const [campaigns, setCampaigns] = useState(null)
  const [loading, setLoading] = useState(true)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const [sort, setSort] = useState('newest')
  const [page, setPage] = useState(1)
  const [error, setError] = useState('')
  const [actionNotice, setActionNotice] = useState(null)
  const [reloadTick, setReloadTick] = useState(0)
  const { showToast } = useToast()

  const deleteController = useCampaignDelete({
    onSuccess: (camp, res, mode) => {
      const text = res.message || (mode === 'archive' ? 'Campaign archived.' : 'Campaign deleted.')
      setActionNotice({ type: 'success', text })
      showToast?.({
        type: 'success',
        title: mode === 'archive' ? 'Campaign archived' : 'Campaign deleted',
        message: text,
      })
      setCampaigns((prev) => (Array.isArray(prev) ? prev.filter((item) => item.id !== camp.id) : prev))
    },
    onError: (message) => {
      setActionNotice({ type: 'danger', text: message })
      showToast?.({ type: 'danger', title: 'Action blocked', message })
    },
  })

  useEffect(() => {
    setPage(1)
  }, [query, filter, sort])

  useEffect(() => {
    let active = true
    setLoading(true)

    const fetchCampaigns = () => {
      listCampaigns({ q: query, filter, sort })
        .then((data) => {
          if (!active) return
          setCampaigns(Array.isArray(data) ? data : [])
          setError('')
        })
        .catch((err) => {
          if (!active) return
          setError(extractApiError(err, 'Could not load campaigns. Is the backend running?'))
        })
        .finally(() => {
          if (active) setLoading(false)
        })
    }

    if (query.trim()) {
      const timer = setTimeout(fetchCampaigns, 200)
      return () => {
        active = false
        clearTimeout(timer)
      }
    }

    fetchCampaigns()
    return () => {
      active = false
    }
  }, [query, filter, sort, reloadTick])

  const resetFilters = () => {
    setQuery('')
    setFilter('all')
    setSort('newest')
    setPage(1)
  }

  const list = Array.isArray(campaigns) ? campaigns : []
  const hasActiveFilters = Boolean(query.trim() || filter !== 'all' || sort !== 'newest')
  const raisingCount = list.filter((c) => !c.is_funded).length
  const fundedCount = list.filter((c) => Boolean(c.is_funded)).length
  const totalTrackedInr = list.reduce(
    (sum, c) => sum + Number(c.current_amount_inr ?? toInr(c.current_amount, c.currency)),
    0,
  )
  const visibleCampaigns = list.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)

  return (
    <div className="container page-pad">
      <div className="section-head">
        <div>
          <div className="mb-16" style={{ marginBottom: 8 }}>
            <span className="badge badge-cyan">Verified INR Marketplace</span>
          </div>
          <h2>Browse Campaigns</h2>
          <p>
            {campaigns && !loading
              ? `${list.length} campaign${list.length === 1 ? '' : 's'} shown`
              : 'Loading approved projects…'}
          </p>
        </div>
        <Link to="/create-campaign" className="btn btn-primary btn-sm">+ Start a Campaign</Link>
      </div>

      <div className="grid-4 mb-24">
        <StatMetricCard
          label="Matching Campaigns"
          value={loading || error ? '—' : list.length}
          helper="Admin-approved & active"
          tone="violet"
          icon="◈"
        />
        <StatMetricCard
          label="Currently Raising"
          value={loading || error ? '—' : raisingCount}
          helper="Open for INR donations"
          tone="verified"
          icon="✓"
        />
        <StatMetricCard
          label="Goal Reached"
          value={loading || error ? '—' : fundedCount}
          helper="Visible for audit trail"
          tone="neutral"
          icon="★"
        />
        <StatMetricCard
          label="Raised Across Results"
          value={loading || error ? '—' : formatInr(totalTrackedInr, 0)}
          helper="Includes historical conversions"
          tone="cyan"
          icon="₹"
        />
      </div>

      <GlassCard padded className="mb-24">
        <div className="filter-bar" style={{ marginBottom: 0 }}>
          <div className="flex gap-8" style={{ flex: 1, minWidth: 240, maxWidth: 440, alignItems: 'center' }}>
            <input
              type="search"
              aria-label="Search campaigns"
              className="search-input"
              style={{ maxWidth: '100%' }}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search campaigns by title, topic, or creator…"
            />
            {query && (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                aria-label="Clear search query"
                onClick={() => setQuery('')}
              >
                ✕
              </button>
            )}
          </div>

          <div className="flex gap-8" style={{ flexWrap: 'wrap', alignItems: 'center' }}>
            {[
              { id: 'all', label: 'All' },
              { id: 'active', label: 'Raising' },
              { id: 'funded', label: 'Funded' },
            ].map((item) => (
              <button
                key={item.id}
                type="button"
                aria-pressed={filter === item.id}
                className={`btn btn-sm ${filter === item.id ? 'btn-primary' : 'btn-outline'}`}
                onClick={() => setFilter(item.id)}
              >
                {item.label}
              </button>
            ))}

            <select
              aria-label="Sort campaigns"
              className="select-pill"
              value={sort}
              onChange={(e) => setSort(e.target.value)}
            >
              <option value="newest">Newest</option>
              <option value="funded">Most Raised</option>
              <option value="goal">Closest to Goal</option>
            </select>

            {hasActiveFilters && (
              <button type="button" className="btn btn-outline btn-sm" onClick={resetFilters}>
                Reset Filters
              </button>
            )}
          </div>
        </div>
      </GlassCard>

      {error && (
        <ErrorState message={error} onRetry={() => setReloadTick((n) => n + 1)} />
      )}

      {actionNotice && (
        <Alert type={actionNotice.type}>{actionNotice.text}</Alert>
      )}

      {loading && !error && <LoadingState variant="skeleton" message="Loading approved campaigns…" />}

      {!loading && !error && campaigns && list.length === 0 && (
        <EmptyState
          icon={hasActiveFilters ? '🔍' : '🚀'}
          title={hasActiveFilters ? 'No matching campaigns' : 'No campaigns live yet'}
          message={hasActiveFilters ? 'No campaigns match your current filters.' : 'No campaigns are live yet. Be the first to start one.'}
          action={
            hasActiveFilters ? (
              <button type="button" className="btn btn-outline btn-sm" onClick={resetFilters}>
                Reset Filters
              </button>
            ) : (
              <Link to="/create-campaign" className="btn btn-primary btn-sm">+ Start a Campaign</Link>
            )
          }
        />
      )}

      {!loading && !error && campaigns && visibleCampaigns.length > 0 && (
        <>
          <div className="grid-3">
            {visibleCampaigns.map((c) => (
              <CampaignCard key={c.id} campaign={c} onDeleteAction={deleteController.openModal} />
            ))}
          </div>
          <PaginationBar
            page={page}
            pageSize={PAGE_SIZE}
            totalItems={list.length}
            onPageChange={setPage}
          />
        </>
      )}

      <CampaignDeleteModal
        target={deleteController.target}
        mode={deleteController.mode}
        busy={deleteController.busy}
        onConfirm={deleteController.confirm}
        onCancel={deleteController.closeModal}
      />
    </div>
  )
}
