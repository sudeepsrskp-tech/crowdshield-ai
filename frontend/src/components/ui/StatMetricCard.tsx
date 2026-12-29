import { useEffect, useState, type ReactNode } from 'react'

export type MetricTone = 'violet' | 'cyan' | 'verified' | 'pending' | 'danger' | 'neutral'

export interface StatMetricCardProps {
  label: string
  value: string | number
  numericTarget?: number
  formatValue?: (val: number) => string
  helper?: string
  delta?: string
  tone?: MetricTone
  icon?: ReactNode
}

const TONE_BADGE_CLASS: Record<MetricTone, string> = {
  violet: 'badge-violet',
  cyan: 'badge-cyan',
  verified: 'badge-verified',
  pending: 'badge-pending',
  danger: 'badge-danger',
  neutral: 'badge-neutral',
}

/**
 * Fintech metric tile with optional reduced-motion-safe numeric count-up.
 */
export function StatMetricCard({
  label,
  value,
  numericTarget,
  formatValue,
  helper,
  delta,
  tone = 'cyan',
  icon,
}: StatMetricCardProps) {
  const [animatedVal, setAnimatedVal] = useState<number | null>(
    typeof numericTarget === 'number' ? numericTarget : null,
  )

  useEffect(() => {
    if (typeof numericTarget !== 'number' || !Number.isFinite(numericTarget)) {
      setAnimatedVal(null)
      return
    }
    const prefersReduced =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches

    if (prefersReduced || typeof window === 'undefined' || typeof window.requestAnimationFrame !== 'function') {
      setAnimatedVal(numericTarget)
      return
    }

    let rafId = 0
    const durationMs = 450
    const startTime = Date.now()
    const tick = () => {
      const elapsed = Date.now() - startTime
      const progress = Math.min(1, elapsed / durationMs)
      const eased = 1 - Math.pow(1 - progress, 3)
      setAnimatedVal(numericTarget * eased)
      if (progress < 1) {
        rafId = window.requestAnimationFrame(tick)
      }
    }
    rafId = window.requestAnimationFrame(tick)
    return () => {
      if (rafId && typeof window.cancelAnimationFrame === 'function') {
        window.cancelAnimationFrame(rafId)
      }
    }
  }, [numericTarget])

  const displayText =
    animatedVal !== null && formatValue
      ? formatValue(animatedVal)
      : animatedVal !== null
        ? Math.round(animatedVal).toLocaleString('en-IN')
        : String(value)

  return (
    <div className="glass-card card-pad" style={{ padding: 20 }}>
      <div className="flex-between gap-8" style={{ alignItems: 'center', marginBottom: 10 }}>
        <span className="text-sm text-dim" style={{ fontWeight: 500 }}>
          {label}
        </span>
        {icon && (
          <span
            aria-hidden="true"
            className={`badge ${TONE_BADGE_CLASS[tone]}`}
            style={{ padding: '4px 8px', fontSize: 12 }}
          >
            {icon}
          </span>
        )}
      </div>

      <div className="stat-num mono" style={{ fontSize: 26, lineHeight: 1.15 }}>
        {displayText}
      </div>

      {(delta || helper) && (
        <div className="flex gap-8 mt-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
          {delta && <span className={`badge ${TONE_BADGE_CLASS[tone]}`}>{delta}</span>}
          {helper && <span className="text-sm text-faint">{helper}</span>}
        </div>
      )}
    </div>
  )
}
