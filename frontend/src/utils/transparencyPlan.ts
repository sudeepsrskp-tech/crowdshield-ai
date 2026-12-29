import { formatInr } from './currency'
import type { AllocationItem, MilestoneItem, TransparencyPlan } from '../types/api'

export const BREAKDOWN_START = '--- Transparency Breakdown ---'
export const BREAKDOWN_END = '--- End Transparency Breakdown ---'
export const DRAFT_STORAGE_KEY = 'crowdshield_campaign_wizard_draft_v1'

export interface AllocationStats {
  totalAllocated: number
  remainingAmount: number
  exceedsGoal: boolean
  overAmount: number
  exactMatch: boolean
  rawPercent: number
  progressPercent: number
}

export interface CampaignWizardDraft {
  step: number
  form: {
    title: string
    description: string
    goal_amount: string
  }
  allocations: AllocationItem[]
  milestones: MilestoneItem[]
  generatedSummary?: string
  planApplied?: boolean
  updatedAt: string
}

export function roundInr(value: number): number {
  return Math.round((Number(value) || 0) * 100) / 100
}

export function calculateAllocationStats(
  allocations: AllocationItem[],
  goalAmount: number | string,
): AllocationStats {
  const goal = roundInr(Number(goalAmount) || 0)
  const totalAllocated = roundInr(
    (allocations || []).reduce((sum, item) => sum + (Number.isFinite(Number(item.amount)) ? Number(item.amount) : 0), 0),
  )
  const remainingAmount = roundInr(goal - totalAllocated)
  const exceedsGoal = goal > 0 && totalAllocated > goal
  const overAmount = exceedsGoal ? roundInr(totalAllocated - goal) : 0
  const exactMatch = goal > 0 && Math.abs(goal - totalAllocated) < 0.01 && totalAllocated > 0
  const rawPercent = goal > 0 ? Math.round((totalAllocated / goal) * 1000) / 10 : 0
  const progressPercent = Math.max(0, Math.min(100, rawPercent))
  return {
    totalAllocated,
    remainingAmount,
    exceedsGoal,
    overAmount,
    exactMatch,
    rawPercent,
    progressPercent,
  }
}

export function validateAllocationInput(
  expenseName: string,
  rawAmount: string | number,
  existing: AllocationItem[],
  editId: string | null = null,
): { valid: boolean; error?: string; expense_name?: string; amount?: number } {
  const trimmed = (expenseName || '').trim()
  if (trimmed.length < 2 || trimmed.length > 120) {
    return { valid: false, error: 'Expense name must be between 2 and 120 characters.' }
  }

  const normalizedKey = trimmed.toLowerCase()
  const isDuplicate = (existing || []).some(
    (item) => item.id !== editId && item.expense_name.trim().toLowerCase() === normalizedKey,
  )
  if (isDuplicate) {
    return { valid: false, error: `"${trimmed}" is already in your fund allocation list.` }
  }

  const num = Number(rawAmount)
  if (!Number.isFinite(num) || num <= 0 || num > 10_000_000) {
    return { valid: false, error: 'Allocation amount must be a positive INR amount up to ₹1,00,00,000.' }
  }

  return { valid: true, expense_name: trimmed, amount: roundInr(num) }
}

export function isValidIsoDate(rawDate: string): boolean {
  const trimmed = (rawDate || '').trim()
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(trimmed)
  if (!match) return false
  const year = Number(match[1])
  const month = Number(match[2])
  const day = Number(match[3])
  if (year < 2020 || year > 2100 || month < 1 || month > 12 || day < 1 || day > 31) {
    return false
  }
  const probe = new Date(Date.UTC(year, month - 1, day))
  return (
    probe.getUTCFullYear() === year &&
    probe.getUTCMonth() === month - 1 &&
    probe.getUTCDate() === day
  )
}

export function validateMilestoneInput(
  title: string,
  targetDate: string,
  description = '',
): { valid: boolean; error?: string; milestone?: Omit<MilestoneItem, 'id'> } {
  const cleanTitle = (title || '').trim()
  if (cleanTitle.length < 3 || cleanTitle.length > 120) {
    return { valid: false, error: 'Milestone title must be between 3 and 120 characters.' }
  }
  const cleanDate = (targetDate || '').trim()
  if (!isValidIsoDate(cleanDate)) {
    return { valid: false, error: 'Enter a valid milestone completion date (YYYY-MM-DD).' }
  }
  const cleanDesc = (description || '').trim()
  if (cleanDesc.length > 400) {
    return { valid: false, error: 'Milestone description cannot exceed 400 characters.' }
  }
  return {
    valid: true,
    milestone: {
      title: cleanTitle,
      target_date: cleanDate,
      description: cleanDesc,
    },
  }
}

export function sortMilestonesChronologically(milestones: MilestoneItem[]): MilestoneItem[] {
  return [...(milestones || [])].sort((a, b) => {
    const cmp = (a.target_date || '').localeCompare(b.target_date || '')
    if (cmp !== 0) return cmp
    return (a.title || '').localeCompare(b.title || '')
  })
}

export function formatBreakdownSummary(
  allocations: AllocationItem[],
  milestones: MilestoneItem[],
  goalAmount: number | string,
): string {
  const stats = calculateAllocationStats(allocations, goalAmount)
  const goal = roundInr(Number(goalAmount) || 0)
  const lines: string[] = []

  if (allocations.length > 0) {
    lines.push('Fund Allocation:')
    for (const item of allocations) {
      const pct = goal > 0 ? Math.round((item.amount / goal) * 1000) / 10 : 0
      const pctText = goal > 0 ? ` (${pct}%)` : ''
      lines.push(`• ${item.expense_name}: ${formatInr(item.amount)}${pctText}`)
    }
    if (goal > 0) {
      const remLabel = stats.exceedsGoal
        ? `Exceeds goal by ${formatInr(stats.overAmount)}`
        : stats.exactMatch
          ? '100% of goal allocated'
          : `Unallocated reserve: ${formatInr(stats.remainingAmount)}`
      lines.push(`Total Allocated: ${formatInr(stats.totalAllocated)} of ${formatInr(goal)} (${remLabel})`)
    } else {
      lines.push(`Total Allocated: ${formatInr(stats.totalAllocated)}`)
    }
  }

  const sorted = sortMilestonesChronologically(milestones)
  if (sorted.length > 0) {
    if (lines.length > 0) lines.push('')
    lines.push('Delivery Timeline:')
    for (const m of sorted) {
      const detail = m.description ? ` — ${m.description}` : ''
      lines.push(`• ${m.target_date}: ${m.title}${detail}`)
    }
  }

  return lines.join('\n').trim()
}

export function splitDescriptionAndBreakdown(description: string): {
  originalStory: string
  generatedSummary: string
  hasBreakdown: boolean
} {
  const text = String(description || '')
  const startIdx = text.indexOf(BREAKDOWN_START)
  if (startIdx === -1) {
    return {
      originalStory: text,
      generatedSummary: '',
      hasBreakdown: false,
    }
  }
  const originalStory = text.slice(0, startIdx).trimEnd()
  const afterStart = text.slice(startIdx + BREAKDOWN_START.length)
  const endIdx = afterStart.indexOf(BREAKDOWN_END)
  const rawSummary = endIdx === -1 ? afterStart : afterStart.slice(0, endIdx)
  return {
    originalStory,
    generatedSummary: rawSummary.trim(),
    hasBreakdown: true,
  }
}

export function mergeDescriptionWithBreakdown(
  currentDescription: string,
  summaryText: string,
): string {
  const { originalStory } = splitDescriptionAndBreakdown(currentDescription)
  const cleanSummary = (summaryText || '').trim()
  if (!cleanSummary) {
    return originalStory
  }
  const base = originalStory.trimEnd()
  const block = `${BREAKDOWN_START}\n${cleanSummary}\n${BREAKDOWN_END}`
  return base ? `${base}\n\n${block}` : block
}

export function buildTransparencyPlanPayload(
  allocations: AllocationItem[],
  milestones: MilestoneItem[],
): TransparencyPlan | null {
  if (allocations.length === 0 && milestones.length === 0) return null
  return {
    allocations: allocations.map((a) => ({
      id: a.id,
      expense_name: a.expense_name.trim(),
      amount: roundInr(a.amount),
    })),
    milestones: sortMilestonesChronologically(milestones).map((m) => ({
      id: m.id,
      title: m.title.trim(),
      target_date: m.target_date.trim(),
      description: (m.description || '').trim(),
    })),
  }
}

export function saveCampaignWizardDraft(draft: CampaignWizardDraft): void {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return
    window.sessionStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify(draft))
  } catch {
    // Ignore storage denial cleanly
  }
}

export function loadCampaignWizardDraft(): CampaignWizardDraft | null {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return null
    const raw = window.sessionStorage.getItem(DRAFT_STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<CampaignWizardDraft>
    if (!parsed || typeof parsed !== 'object' || !parsed.form) return null
    return {
      step: parsed.step === 2 || parsed.step === 3 ? parsed.step : 1,
      form: {
        title: String(parsed.form.title || ''),
        description: String(parsed.form.description || ''),
        goal_amount: String(parsed.form.goal_amount || ''),
      },
      allocations: Array.isArray(parsed.allocations) ? parsed.allocations : [],
      milestones: Array.isArray(parsed.milestones) ? parsed.milestones : [],
      generatedSummary: String(parsed.generatedSummary || ''),
      planApplied: Boolean(parsed.planApplied),
      updatedAt: String(parsed.updatedAt || ''),
    }
  } catch {
    return null
  }
}

export function clearCampaignWizardDraft(): void {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return
    window.sessionStorage.removeItem(DRAFT_STORAGE_KEY)
  } catch {
    // Ignore storage errors cleanly
  }
}
