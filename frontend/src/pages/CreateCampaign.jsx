import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import Alert from '../components/Alert'
import { GlassCard } from '../components/ui/GlassCard'
import { useToast } from '../components/ui/ToastProvider'
import TransparencyStep from '../components/wizard/TransparencyStep'
import { useAuth } from '../context/AuthContext'
import { createCampaign, extractApiError } from '../services/campaignService'
import { formatInr } from '../utils/currency'
import {
  buildTransparencyPlanPayload,
  calculateAllocationStats,
  clearCampaignWizardDraft,
  loadCampaignWizardDraft,
  mergeDescriptionWithBreakdown,
  saveCampaignWizardDraft,
  sortMilestonesChronologically,
  splitDescriptionAndBreakdown,
} from '../utils/transparencyPlan'

const GOAL_PRESETS = [5000, 25000, 50000, 100000, 500000]
const WIZARD_STEPS = [
  { id: 1, title: 'Story & INR Goal' },
  { id: 2, title: 'Transparency Plan' },
  { id: 3, title: 'Review & Submit' },
]

export default function CreateCampaign() {
  const auth = useAuth()
  const user = auth?.user || null
  const { showToast } = useToast()
  const navigate = useNavigate()

  const initialDraft = loadCampaignWizardDraft()
  const [step, setStep] = useState(() => initialDraft?.step || 1)
  const [form, setForm] = useState(
    () => initialDraft?.form || { title: '', description: '', goal_amount: '' },
  )
  const [allocations, setAllocations] = useState(() => initialDraft?.allocations || [])
  const [milestones, setMilestones] = useState(() => initialDraft?.milestones || [])
  const [planApplied, setPlanApplied] = useState(() => Boolean(initialDraft?.planApplied))
  const [restoredDraft, setRestoredDraft] = useState(() => Boolean(initialDraft && (initialDraft.form.title || initialDraft.allocations.length || initialDraft.milestones.length)))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const needsProfile = Boolean(user && !user.profile_complete && !user.is_admin)

  useEffect(() => {
    saveCampaignWizardDraft({
      step,
      form,
      allocations,
      milestones,
      planApplied,
      updatedAt: new Date().toISOString(),
    })
  }, [step, form, allocations, milestones, planApplied])

  const update = (k) => (e) => {
    setForm((prev) => ({ ...prev, [k]: e.target.value }))
    if (error) setError('')
  }

  const validateCoreFields = () => {
    const title = form.title.trim()
    const desc = form.description.trim()
    const goal = Number(form.goal_amount)
    if (title.length < 3 || title.length > 150) {
      return 'Campaign title must be between 3 and 150 characters.'
    }
    if (desc.length < 10) {
      return 'Campaign description must be at least 10 characters.'
    }
    if (!Number.isFinite(goal) || goal < 100 || goal > 10000000) {
      return 'Goal amount must be between ₹100 and ₹1,00,00,000.'
    }
    return ''
  }

  const goToStep = (nextStep) => {
    if (nextStep > 1) {
      const validationMsg = validateCoreFields()
      if (validationMsg) {
        setError(validationMsg)
        return
      }
    }
    setError('')
    setStep(nextStep)
  }

  const handleApplyBreakdown = (summaryText) => {
    setForm((prev) => ({
      ...prev,
      description: mergeDescriptionWithBreakdown(prev.description, summaryText),
    }))
    setPlanApplied(true)
    showToast({
      type: 'info',
      title: 'Transparency breakdown updated',
      message: 'Readable allocation and milestone summary merged without overwriting your story.',
    })
  }

  const handleUpdateGeneratedSummary = (summaryText) => {
    setForm((prev) => ({
      ...prev,
      description: mergeDescriptionWithBreakdown(prev.description, summaryText),
    }))
    setPlanApplied(Boolean(summaryText.trim()))
  }

  const handleDiscardDraft = () => {
    clearCampaignWizardDraft()
    setStep(1)
    setForm({ title: '', description: '', goal_amount: '' })
    setAllocations([])
    setMilestones([])
    setPlanApplied(false)
    setRestoredDraft(false)
    setError('')
    showToast({ type: 'info', title: 'Draft cleared', message: 'Started a fresh campaign draft.' })
  }

  const submit = async (e) => {
    e.preventDefault()
    const validationMsg = validateCoreFields()
    if (validationMsg) {
      setError(validationMsg)
      setStep(1)
      return
    }

    setError('')
    setBusy(true)
    try {
      const transparencyPlan = buildTransparencyPlanPayload(allocations, milestones)
      const data = await createCampaign({
        title: form.title.trim(),
        description: form.description.trim(),
        goal_amount: Number(form.goal_amount),
        transparency_plan: transparencyPlan,
      })
      clearCampaignWizardDraft()
      showToast({
        type: 'success',
        title: 'Campaign submitted',
        message: data.message || 'Queued for administrator review.',
      })
      navigate('/dashboard', {
        state: {
          justSubmitted: true,
          tab: 'My Campaigns',
          createdCampaign: {
            id: data.campaign_id,
            title: form.title.trim(),
          },
        },
      })
    } catch (err) {
      setError(extractApiError(err, 'Could not create campaign.'))
    } finally {
      setBusy(false)
    }
  }

  const goalNum = Number(form.goal_amount)
  const previewGoal = Number.isFinite(goalNum) && goalNum > 0 ? formatInr(goalNum, 0) : '₹50,000'
  const coreValid = !validateCoreFields()
  const allocStats = calculateAllocationStats(allocations, goalNum)
  const sortedMilestones = sortMilestonesChronologically(milestones)
  const splitDesc = splitDescriptionAndBreakdown(form.description)

  return (
    <div className="container page-pad">
      <div className="section-head">
        <div>
          <div className="mb-16" style={{ marginBottom: 8 }}>
            <span className="badge badge-violet">Creator Studio · Guided Wizard</span>
          </div>
          <h1>Create a Campaign</h1>
          <p>Structure your story, itemize your transparency plan, and submit for human review.</p>
        </div>
        <div className="flex gap-8" style={{ flexWrap: 'wrap' }}>
          {(form.title || allocations.length > 0 || milestones.length > 0) && (
            <button type="button" className="btn btn-ghost btn-sm" onClick={handleDiscardDraft}>
              Discard Draft
            </button>
          )}
          <Link to="/dashboard" className="btn btn-outline btn-sm">← Back to Dashboard</Link>
        </div>
      </div>

      {restoredDraft && (
        <Alert type="info">
          <div className="flex-between gap-8" style={{ flexWrap: 'wrap' }}>
            <span>Restored your saved campaign draft cleanly.</span>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setRestoredDraft(false)}>
              Dismiss
            </button>
          </div>
        </Alert>
      )}

      {needsProfile && (
        <Alert type="warning">
          <div>
            <strong>Complete your profile first.</strong> Please complete your profile details before submitting a fundraising campaign.{' '}
            <Link to="/dashboard?tab=Profile" style={{ fontWeight: 600, textDecoration: 'underline', color: 'var(--cyan-2)' }}>
              Go to Profile
            </Link>
          </div>
        </Alert>
      )}

      {error && <Alert type="danger">{error}</Alert>}

      <div className="flex gap-8 mb-24" role="tablist" aria-label="Campaign wizard steps" style={{ flexWrap: 'wrap' }}>
        {WIZARD_STEPS.map((s) => {
          const active = step === s.id
          return (
            <button
              key={s.id}
              type="button"
              role="tab"
              aria-selected={active}
              className={`btn btn-sm ${active ? 'btn-primary' : 'btn-outline'}`}
              onClick={() => goToStep(s.id)}
            >
              <span className="mono">{String(s.id).padStart(2, '0')}</span>
              <span>{s.title}</span>
            </button>
          )
        })}
      </div>

      <form onSubmit={submit}>
        <div className="detail-grid">
          <GlassCard
            title={`Step ${step} of ${WIZARD_STEPS.length}: ${WIZARD_STEPS[step - 1].title}`}
            badge={<span className={`badge ${coreValid ? 'badge-verified' : 'badge-neutral'}`}>{coreValid ? 'Core Valid' : 'Draft'}</span>}
          >
            {step === 1 && (
              <>
                <div className="field">
                  <div className="flex-between">
                    <label htmlFor="campaign-title">Campaign Title</label>
                    <span className="text-sm text-faint mono">{form.title.length}/150</span>
                  </div>
                  <input
                    id="campaign-title"
                    required
                    minLength={3}
                    maxLength={150}
                    value={form.title}
                    onChange={update('title')}
                    placeholder="e.g. Community Solar Microgrid for Rural Clinic"
                  />
                </div>

                <div className="field">
                  <div className="flex-between">
                    <label htmlFor="campaign-description">Campaign Description</label>
                    <span className="text-sm text-faint mono">{form.description.trim().length} chars</span>
                  </div>
                  <textarea
                    id="campaign-description"
                    required
                    minLength={10}
                    value={form.description}
                    onChange={update('description')}
                    placeholder="Describe your campaign in detail. What problem are you solving? How will INR funds be used?"
                  />
                </div>

                <div className="field">
                  <label htmlFor="campaign-goal">Fundraising Goal (₹)</label>
                  <div className="preset-row">
                    {GOAL_PRESETS.map((preset) => (
                      <button
                        key={preset}
                        type="button"
                        className={`btn btn-sm ${Number(form.goal_amount) === preset ? 'btn-primary' : 'btn-outline'}`}
                        onClick={() => {
                          setForm((prev) => ({ ...prev, goal_amount: String(preset) }))
                          if (error) setError('')
                        }}
                      >
                        {formatInr(preset, 0)}
                      </button>
                    ))}
                  </div>
                  <input
                    id="campaign-goal"
                    type="number"
                    min="100"
                    max="10000000"
                    step="1"
                    required
                    value={form.goal_amount}
                    onChange={update('goal_amount')}
                    placeholder="e.g. 50000"
                  />
                  <div className="field-hint">Goal between ₹100 and ₹1,00,00,000.</div>
                </div>

                <div className="flex gap-8" style={{ justifyContent: 'flex-end' }}>
                  <button type="button" className="btn btn-outline" onClick={() => goToStep(2)}>
                    Next: Transparency Plan →
                  </button>
                </div>
              </>
            )}

            {step === 2 && (
              <TransparencyStep
                goalAmount={form.goal_amount}
                description={form.description}
                allocations={allocations}
                milestones={milestones}
                planApplied={planApplied}
                onChangeAllocations={setAllocations}
                onChangeMilestones={setMilestones}
                onApplyBreakdown={handleApplyBreakdown}
                onUpdateGeneratedSummary={handleUpdateGeneratedSummary}
                onBack={() => goToStep(1)}
                onNext={() => goToStep(3)}
              />
            )}

            {step === 3 && (
              <>
                <div className="security-note" style={{ flexDirection: 'column', gap: 10, marginTop: 0, marginBottom: 18 }}>
                  <div className="flex-between w-full">
                    <span className="text-sm text-dim">Campaign Title</span>
                    <strong style={{ color: 'var(--ink)' }}>{form.title.trim() || '—'}</strong>
                  </div>
                  <div className="flex-between w-full">
                    <span className="text-sm text-dim">Target Goal</span>
                    <strong className="mono" style={{ color: 'var(--cyan-2)' }}>{previewGoal}</strong>
                  </div>
                  <div className="flex-between w-full">
                    <span className="text-sm text-dim">Fund Allocations</span>
                    <strong className="mono" style={{ color: allocStats.exceedsGoal ? 'var(--danger-bright)' : 'var(--ink)' }}>
                      {allocations.length} item{allocations.length === 1 ? '' : 's'} ({formatInr(allocStats.totalAllocated)})
                    </strong>
                  </div>
                  <div className="flex-between w-full">
                    <span className="text-sm text-dim">Milestones Planned</span>
                    <strong className="mono" style={{ color: 'var(--ink)' }}>{sortedMilestones.length}</strong>
                  </div>
                  <div className="flex-between w-full">
                    <span className="text-sm text-dim">Profile Verification</span>
                    <span className={`badge ${needsProfile ? 'badge-pending' : 'badge-verified'}`}>
                      {needsProfile ? 'Incomplete' : 'Ready'}
                    </span>
                  </div>
                </div>

                {allocStats.exceedsGoal && (
                  <Alert type="warning">
                    Note: Your itemized expenses exceed your Step 1 fundraising goal by {formatInr(allocStats.overAmount)}.
                  </Alert>
                )}

                <div className="field">
                  <label>Final Description Preview</label>
                  <div
                    style={{
                      background: 'var(--surface-2)',
                      border: '1px solid var(--line)',
                      borderRadius: 10,
                      padding: 14,
                      whiteSpace: 'pre-line',
                      fontSize: 13.5,
                      color: 'var(--text)',
                    }}
                  >
                    {form.description.trim()}
                  </div>
                  {splitDesc.hasBreakdown && (
                    <div className="field-hint">
                      Original story and Transparency Breakdown block are clearly delimited and preserved.
                    </div>
                  )}
                </div>

                <div className="flex-between gap-12" style={{ flexWrap: 'wrap' }}>
                  <button type="button" className="btn btn-outline" onClick={() => goToStep(2)}>
                    ← Back
                  </button>
                  <button type="button" className="btn btn-ghost" onClick={() => goToStep(1)}>
                    Edit Step 1
                  </button>
                </div>
              </>
            )}
          </GlassCard>

          <div className="flex-col gap-16" style={{ position: 'sticky', top: 92 }}>
            <GlassCard title="Live Donor Card Preview" subtitle="How donors see your campaign once approved">
              <div className="glass-card campaign-card" style={{ background: 'var(--surface-2)' }}>
                <div className="campaign-card-top">
                  <div className="flex-between mb-16" style={{ marginBottom: 10 }}>
                    <span className="badge badge-pending">Pending Admin</span>
                    <span className="text-sm text-dim mono">0 donations</span>
                  </div>
                  <div className="campaign-title">{form.title.trim() || 'Your campaign title'}</div>
                </div>
                <div className="campaign-card-body">
                  <div className="campaign-desc">
                    {form.description.trim() || 'Your campaign summary and impact plan appear here once entered.'}
                  </div>
                  <div>
                    <div className="progress mb-16" style={{ marginBottom: 8 }}>
                      <div className="progress-fill" style={{ width: '0%' }} />
                    </div>
                    <div className="campaign-meta">
                      <span className="mono" style={{ color: 'var(--cyan-2)', fontWeight: 600 }}>₹0 raised</span>
                      <span className="mono">0% of {previewGoal}</span>
                    </div>
                  </div>
                  <div className="flex-between">
                    <span className="campaign-creator">by {user?.username || 'creator'}</span>
                    <span className="badge badge-neutral">Preview</span>
                  </div>
                </div>
              </div>
            </GlassCard>

            <GlassCard>
              <div className="alert alert-info" style={{ marginBottom: 16 }}>
                <div>
                  <strong>Admin review required.</strong> Every campaign is checked by our admin team before going live. Supporting documents uploaded after submission assist human review—never auto-approving a campaign.
                </div>
              </div>

              {step !== 1 && (
                <div className="text-sm text-dim mb-16">
                  Goal between ₹100 and ₹1,00,00,000. Current target: <strong className="mono">{previewGoal}</strong>
                </div>
              )}

              <button type="submit" className="btn btn-primary btn-block" disabled={busy || needsProfile}>
                {busy && <span className="spinner" />} {busy ? 'Submitting…' : 'Submit for Review'}
              </button>
            </GlassCard>
          </div>
        </div>
      </form>
    </div>
  )
}
