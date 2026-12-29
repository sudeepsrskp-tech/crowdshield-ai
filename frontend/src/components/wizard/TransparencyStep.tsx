import { useState } from 'react'
import Alert from '../Alert'
import type { AllocationItem, MilestoneItem } from '../../types/api'
import { formatInr } from '../../utils/currency'
import {
  calculateAllocationStats,
  formatBreakdownSummary,
  sortMilestonesChronologically,
  splitDescriptionAndBreakdown,
  validateAllocationInput,
  validateMilestoneInput,
} from '../../utils/transparencyPlan'

export interface TransparencyStepProps {
  goalAmount: number | string
  description: string
  allocations: AllocationItem[]
  milestones: MilestoneItem[]
  planApplied: boolean
  onChangeAllocations: (next: AllocationItem[]) => void
  onChangeMilestones: (next: MilestoneItem[]) => void
  onApplyBreakdown: (summaryText: string) => void
  onUpdateGeneratedSummary: (summaryText: string) => void
  onBack: () => void
  onNext: () => void
}

export default function TransparencyStep({
  goalAmount,
  description,
  allocations,
  milestones,
  planApplied,
  onChangeAllocations,
  onChangeMilestones,
  onApplyBreakdown,
  onUpdateGeneratedSummary,
  onBack,
  onNext,
}: TransparencyStepProps) {
  // Allocation editor state
  const [expenseName, setExpenseName] = useState('')
  const [expenseAmount, setExpenseAmount] = useState('')
  const [editingAllocId, setEditingAllocId] = useState<string | null>(null)
  const [allocError, setAllocError] = useState('')

  // Milestone editor state
  const [milestoneTitle, setMilestoneTitle] = useState('')
  const [milestoneDate, setMilestoneDate] = useState('')
  const [milestoneDesc, setMilestoneDesc] = useState('')
  const [editingMilestoneId, setEditingMilestoneId] = useState<string | null>(null)
  const [milestoneError, setMilestoneError] = useState('')

  const goalNum = Number(goalAmount) || 0
  const stats = calculateAllocationStats(allocations, goalNum)
  const sortedMilestones = sortMilestonesChronologically(milestones)
  const splitDesc = splitDescriptionAndBreakdown(description)

  const handleSaveAllocation = () => {
    const check = validateAllocationInput(expenseName, expenseAmount, allocations, editingAllocId)
    if (!check.valid || check.amount == null || !check.expense_name) {
      setAllocError(check.error || 'Enter a valid expense name and amount.')
      return
    }
    setAllocError('')

    if (editingAllocId) {
      onChangeAllocations(
        allocations.map((item) =>
          item.id === editingAllocId
            ? { ...item, expense_name: check.expense_name!, amount: check.amount! }
            : item,
        ),
      )
      setEditingAllocId(null)
    } else {
      const nextItem: AllocationItem = {
        id: `alloc-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        expense_name: check.expense_name,
        amount: check.amount,
      }
      onChangeAllocations([...allocations, nextItem])
    }
    setExpenseName('')
    setExpenseAmount('')
  }

  const startEditAllocation = (item: AllocationItem) => {
    setEditingAllocId(item.id)
    setExpenseName(item.expense_name)
    setExpenseAmount(String(item.amount))
    setAllocError('')
  }

  const cancelEditAllocation = () => {
    setEditingAllocId(null)
    setExpenseName('')
    setExpenseAmount('')
    setAllocError('')
  }

  const removeAllocation = (id: string) => {
    if (editingAllocId === id) cancelEditAllocation()
    onChangeAllocations(allocations.filter((item) => item.id !== id))
  }

  const handleSaveMilestone = () => {
    const check = validateMilestoneInput(milestoneTitle, milestoneDate, milestoneDesc)
    if (!check.valid || !check.milestone) {
      setMilestoneError(check.error || 'Enter a valid milestone title and completion date.')
      return
    }
    setMilestoneError('')

    const nextList = editingMilestoneId
      ? milestones.map((m) => (m.id === editingMilestoneId ? { ...m, ...check.milestone! } : m))
      : [
          ...milestones,
          {
            id: `ms-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
            ...check.milestone,
          },
        ]

    onChangeMilestones(sortMilestonesChronologically(nextList))
    setEditingMilestoneId(null)
    setMilestoneTitle('')
    setMilestoneDate('')
    setMilestoneDesc('')
  }

  const startEditMilestone = (m: MilestoneItem) => {
    setEditingMilestoneId(m.id)
    setMilestoneTitle(m.title)
    setMilestoneDate(m.target_date)
    setMilestoneDesc(m.description || '')
    setMilestoneError('')
  }

  const cancelEditMilestone = () => {
    setEditingMilestoneId(null)
    setMilestoneTitle('')
    setMilestoneDate('')
    setMilestoneDesc('')
    setMilestoneError('')
  }

  const removeMilestone = (id: string) => {
    if (editingMilestoneId === id) cancelEditMilestone()
    onChangeMilestones(milestones.filter((m) => m.id !== id))
  }

  const handleGenerateBreakdown = () => {
    const summary = formatBreakdownSummary(allocations, sortedMilestones, goalNum)
    if (!summary) return
    onApplyBreakdown(summary)
  }

  const barBackground = stats.exceedsGoal
    ? 'linear-gradient(90deg, var(--danger), #FB7185)'
    : stats.exactMatch
      ? 'linear-gradient(90deg, var(--verified), var(--verified-bright))'
      : 'linear-gradient(90deg, var(--accent-2), var(--cyan-2))'

  return (
    <div className="flex-col gap-24">
      {/* ── Section 1: Fund Allocation Breakdown ── */}
      <div
        className="glass-card card-pad"
        style={{ background: 'var(--surface-2)', borderColor: stats.exceedsGoal ? 'rgba(244,63,94,0.35)' : undefined }}
      >
        <div className="flex-between gap-12 mb-16" style={{ flexWrap: 'wrap' }}>
          <div>
            <h3 style={{ margin: 0, fontSize: 16 }}>1. Fund Allocation Breakdown</h3>
            <p className="text-sm text-dim" style={{ margin: '4px 0 0' }}>
              Itemize exactly how INR funds will be spent against your {formatInr(goalNum)} goal.
            </p>
          </div>
          <span
            className={`badge ${
              stats.exceedsGoal ? 'badge-danger' : stats.exactMatch ? 'badge-verified' : 'badge-cyan'
            }`}
          >
            {stats.exceedsGoal
              ? `Exceeds Goal (${stats.rawPercent}%)`
              : stats.exactMatch
                ? '100% Allocated'
                : `${stats.rawPercent}% Allocated`}
          </span>
        </div>

        {/* Dynamic animated allocation comparison metrics */}
        <div className="grid-3 mb-16">
          <div className="glass-card card-pad" style={{ padding: 12, background: 'var(--surface)' }}>
            <div className="text-sm text-dim">Campaign Goal</div>
            <div className="mono" style={{ fontSize: 17, fontWeight: 700, color: 'var(--ink)' }}>
              {formatInr(goalNum)}
            </div>
          </div>
          <div className="glass-card card-pad" style={{ padding: 12, background: 'var(--surface)' }}>
            <div className="text-sm text-dim">Total Allocated</div>
            <div
              className="mono"
              data-testid="allocation-total"
              style={{
                fontSize: 17,
                fontWeight: 700,
                color: stats.exceedsGoal ? 'var(--danger-bright)' : 'var(--cyan-2)',
              }}
            >
              {formatInr(stats.totalAllocated)}
            </div>
          </div>
          <div className="glass-card card-pad" style={{ padding: 12, background: 'var(--surface)' }}>
            <div className="text-sm text-dim">{stats.exceedsGoal ? 'Over Budget By' : 'Remaining Goal'}</div>
            <div
              className="mono"
              data-testid="allocation-remaining"
              style={{
                fontSize: 17,
                fontWeight: 700,
                color: stats.exceedsGoal
                  ? 'var(--danger-bright)'
                  : stats.exactMatch
                    ? 'var(--verified-bright)'
                    : 'var(--ink)',
              }}
            >
              {stats.exceedsGoal ? formatInr(stats.overAmount) : formatInr(stats.remainingAmount)}
            </div>
          </div>
        </div>

        <div className="progress mb-16" aria-label="Fund allocation vs goal progress">
          <div
            className="progress-fill"
            style={{
              width: `${stats.progressPercent}%`,
              background: barBackground,
            }}
          />
        </div>

        {stats.exceedsGoal && (
          <Alert type="warning">
            Total allocated expenses ({formatInr(stats.totalAllocated)}) exceed your Step 1 goal ({formatInr(goalNum)}) by{' '}
            <strong>{formatInr(stats.overAmount)}</strong>. Adjust line items or update your fundraising goal in Step 1.
          </Alert>
        )}

        {allocError && <Alert type="danger">{allocError}</Alert>}

        <div className="grid-2" style={{ gap: 12, alignItems: 'end', marginBottom: 12 }}>
          <div className="field" style={{ marginBottom: 0 }}>
            <label htmlFor="alloc-expense-name">Expense Name</label>
            <input
              id="alloc-expense-name"
              value={expenseName}
              onChange={(e) => {
                setExpenseName(e.target.value)
                if (allocError) setAllocError('')
              }}
              placeholder="e.g. Solar Panels & Inverter"
            />
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label htmlFor="alloc-amount">Amount (₹ INR)</label>
            <input
              id="alloc-amount"
              type="number"
              min="1"
              max="10000000"
              step="0.01"
              value={expenseAmount}
              onChange={(e) => {
                setExpenseAmount(e.target.value)
                if (allocError) setAllocError('')
              }}
              placeholder="e.g. 35000"
            />
          </div>
        </div>

        <div className="flex gap-8 mb-16" style={{ flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-primary btn-sm" onClick={handleSaveAllocation}>
            {editingAllocId ? 'Save Allocation' : '+ Add Allocation'}
          </button>
          {editingAllocId && (
            <button type="button" className="btn btn-outline btn-sm" onClick={cancelEditAllocation}>
              Cancel Edit
            </button>
          )}
        </div>

        {allocations.length === 0 ? (
          <p className="text-sm text-dim" style={{ margin: 0 }}>
            No expense items added yet. Add itemized costs above to strengthen donor &amp; admin trust.
          </p>
        ) : (
          <div className="flex-col gap-8">
            {allocations.map((item) => {
              const pct = goalNum > 0 ? Math.round((item.amount / goalNum) * 1000) / 10 : 0
              return (
                <div
                  key={item.id}
                  className="glass-card card-pad flex-between gap-12"
                  style={{ padding: '10px 14px', background: 'var(--surface)', flexWrap: 'wrap' }}
                >
                  <div>
                    <strong style={{ color: 'var(--ink)' }}>{item.expense_name}</strong>
                    <div className="text-sm text-dim mono">
                      {formatInr(item.amount)} {goalNum > 0 ? `(${pct}% of goal)` : ''}
                    </div>
                  </div>
                  <div className="flex gap-8">
                    <button
                      type="button"
                      className="btn btn-outline btn-sm"
                      aria-label={`Edit allocation ${item.expense_name}`}
                      onClick={() => startEditAllocation(item)}
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      aria-label={`Remove allocation ${item.expense_name}`}
                      onClick={() => removeAllocation(item.id)}
                    >
                      Remove
                    </button>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* ── Section 2: Expected Milestone Timeline ── */}
      <div className="glass-card card-pad" style={{ background: 'var(--surface-2)' }}>
        <div className="flex-between gap-12 mb-16" style={{ flexWrap: 'wrap' }}>
          <div>
            <h3 style={{ margin: 0, fontSize: 16 }}>2. Expected Milestone Timeline</h3>
            <p className="text-sm text-dim" style={{ margin: '4px 0 0' }}>
              Add dated delivery milestones; items stay sorted chronologically.
            </p>
          </div>
          <span className="badge badge-violet">{sortedMilestones.length} Milestone{sortedMilestones.length === 1 ? '' : 's'}</span>
        </div>

        {milestoneError && <Alert type="danger">{milestoneError}</Alert>}

        <div className="grid-2" style={{ gap: 12, marginBottom: 12 }}>
          <div className="field" style={{ marginBottom: 0 }}>
            <label htmlFor="milestone-title">Milestone Title</label>
            <input
              id="milestone-title"
              value={milestoneTitle}
              onChange={(e) => {
                setMilestoneTitle(e.target.value)
                if (milestoneError) setMilestoneError('')
              }}
              placeholder="e.g. Vendor Hardware Procurement"
            />
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label htmlFor="milestone-date">Expected Completion Date</label>
            <input
              id="milestone-date"
              type="date"
              value={milestoneDate}
              onChange={(e) => {
                setMilestoneDate(e.target.value)
                if (milestoneError) setMilestoneError('')
              }}
            />
          </div>
        </div>

        <div className="field" style={{ marginBottom: 12 }}>
          <label htmlFor="milestone-desc">Description (Optional)</label>
          <input
            id="milestone-desc"
            maxLength={400}
            value={milestoneDesc}
            onChange={(e) => {
              setMilestoneDesc(e.target.value)
              if (milestoneError) setMilestoneError('')
            }}
            placeholder="e.g. Purchase 4 panels & battery inverter with GST invoice"
          />
        </div>

        <div className="flex gap-8 mb-16" style={{ flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-primary btn-sm" onClick={handleSaveMilestone}>
            {editingMilestoneId ? 'Save Milestone' : '+ Add Milestone'}
          </button>
          {editingMilestoneId && (
            <button type="button" className="btn btn-outline btn-sm" onClick={cancelEditMilestone}>
              Cancel Edit
            </button>
          )}
        </div>

        {sortedMilestones.length === 0 ? (
          <p className="text-sm text-dim" style={{ margin: 0 }}>
            No delivery milestones added yet.
          </p>
        ) : (
          <div
            className="flex-col gap-12"
            style={{
              borderLeft: '2px solid var(--muted-green)',
              paddingLeft: 16,
              marginLeft: 6,
            }}
          >
            {sortedMilestones.map((m, idx) => (
              <div
                key={m.id}
                className="glass-card card-pad"
                style={{ padding: '10px 14px', background: 'var(--surface)', position: 'relative' }}
              >
                <div className="flex-between gap-12" style={{ flexWrap: 'wrap', alignItems: 'center' }}>
                  <div className="flex gap-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
                    <span className="badge badge-cyan mono">{m.target_date}</span>
                    <strong style={{ color: 'var(--ink)' }}>
                      {idx + 1}. {m.title}
                    </strong>
                  </div>
                  <div className="flex gap-8">
                    <button
                      type="button"
                      className="btn btn-outline btn-sm"
                      aria-label={`Edit milestone ${m.title}`}
                      onClick={() => startEditMilestone(m)}
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      aria-label={`Remove milestone ${m.title}`}
                      onClick={() => removeMilestone(m.id)}
                    >
                      Remove
                    </button>
                  </div>
                </div>
                {m.description && (
                  <p className="text-sm text-dim" style={{ margin: '6px 0 0' }}>
                    {m.description}
                  </p>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* ── Section 3: Add Breakdown to Description ── */}
      <div className="glass-card card-pad" style={{ background: 'var(--surface-2)' }}>
        <div className="flex-between gap-12 mb-12" style={{ flexWrap: 'wrap' }}>
          <div>
            <h3 style={{ margin: 0, fontSize: 16 }}>3. Campaign Description Summary</h3>
            <p className="text-sm text-dim" style={{ margin: '4px 0 0' }}>
              Generates a clean summary below your original story without duplicating or overwriting it.
            </p>
          </div>
          <button
            type="button"
            className="btn btn-outline btn-sm"
            disabled={allocations.length === 0 && sortedMilestones.length === 0}
            onClick={handleGenerateBreakdown}
          >
            {planApplied || splitDesc.hasBreakdown ? '↻ Update Breakdown in Description' : '+ Add Breakdown to Description'}
          </button>
        </div>

        <div className="flex-col gap-12">
          <div>
            <div className="text-sm text-dim mb-4">Original Story (Preserved from Step 1)</div>
            <div
              data-testid="original-story-preview"
              style={{
                background: 'var(--surface)',
                border: '1px solid var(--line)',
                borderRadius: 8,
                padding: '10px 12px',
                fontSize: 13.5,
                color: 'var(--text)',
                whiteSpace: 'pre-line',
              }}
            >
              {splitDesc.originalStory || '—'}
            </div>
          </div>

          {splitDesc.hasBreakdown && (
            <div className="field" style={{ marginBottom: 0 }}>
              <label htmlFor="generated-summary-editor">
                Generated Transparency Summary (Editable — kept separate from your story)
              </label>
              <textarea
                id="generated-summary-editor"
                rows={5}
                value={splitDesc.generatedSummary}
                onChange={(e) => onUpdateGeneratedSummary(e.target.value)}
              />
            </div>
          )}
        </div>
      </div>

      <div className="alert alert-info" style={{ margin: 0 }}>
        Supporting invoices, vendor quotations, or PDFs can be uploaded securely via FastAPI v2 right after clicking{' '}
        <strong>Submit for Review</strong> so they link to your new Campaign ID for OCR &amp; RAG analysis.
      </div>

      <div className="flex-between gap-12" style={{ flexWrap: 'wrap' }}>
        <button type="button" className="btn btn-outline" onClick={onBack}>
          ← Back
        </button>
        <button type="button" className="btn btn-outline" onClick={onNext}>
          Next: Review &amp; Submit →
        </button>
      </div>
    </div>
  )
}
