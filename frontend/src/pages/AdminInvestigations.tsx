import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import api from '../api'
import InvestigationWorkbench, { type CampaignOption } from '../components/InvestigationWorkbench'

export default function AdminInvestigations() {
  const [options, setOptions] = useState<CampaignOption[]>([])
  const [searchParams] = useSearchParams()
  const rawParam = Number(searchParams.get('campaignId'))
  const initialCampaignId = Number.isInteger(rawParam) && rawParam >= 1 ? rawParam : 1

  useEffect(() => {
    api
      .get<Array<{ id: number; title: string; status?: string }>>('/api/admin/campaigns')
      .then(({ data }) => {
        if (Array.isArray(data)) {
          setOptions(data.map((c) => ({ id: c.id, title: c.title, status: c.status })))
        }
      })
      .catch(() => {
        // Admin can still query FastAPI v2 directly even if Flask admin list isn't active
      })
  }, [])

  return (
    <div className="container page-pad flex-col gap-24">
      <div className="section-head" style={{ flexWrap: 'wrap', gap: 12 }}>
        <div>
          <div className="mb-16" style={{ marginBottom: 8 }}>
            <span className="badge badge-verified">AI Intelligence Centre · Read-Only Tools</span>
          </div>
          <h2>CrowdShield AI — Investigation Workspace</h2>
          <p>
            Inspect ML v2 anomaly leads, NetworkX donor graphs, document OCR, pgvector RAG citations,
            bounded LLM briefings, LangGraph workflows, and Sepolia receipts — human review stays final.
          </p>
        </div>
        <div className="flex gap-8">
          <Link to="/admin" className="btn btn-outline btn-sm">
            ← Back to Admin Panel
          </Link>
        </div>
      </div>

      <InvestigationWorkbench
        initialCampaignId={initialCampaignId}
        campaignOptions={options}
      />
    </div>
  )
}
