export interface RiskGaugeProps {
  score: number
  riskLevel?: 'Low' | 'Medium' | 'High' | string
  label?: string
  note?: string
}

const LEVEL_STYLES: Record<string, { stroke: string; badge: string }> = {
  Low: { stroke: '#245746', badge: 'badge-verified' },
  Medium: { stroke: '#E8B65A', badge: 'badge-pending' },
  High: { stroke: '#A62C3B', badge: 'badge-danger' },
}

/**
 * Radial SVG signal gauge for anomaly/risk scores. Presents scores strictly as
 * screening triage indicators requiring human review, never proof of fraud.
 */
export function RiskGauge({
  score,
  riskLevel,
  label = 'Screening Signal',
  note = 'Review signal only — not proof of fraud.',
}: RiskGaugeProps) {
  const clamped = Math.max(0, Math.min(1, Number.isFinite(score) ? score : 0))
  const percent = Math.round(clamped * 100)
  const resolvedLevel =
    riskLevel || (clamped >= 0.7 ? 'High' : clamped >= 0.35 ? 'Medium' : 'Low')
  const palette = LEVEL_STYLES[resolvedLevel] || LEVEL_STYLES.Medium

  const radius = 34
  const circumference = Math.PI * radius
  const dashOffset = circumference * (1 - clamped)

  return (
    <div className="glass-card card-pad" style={{ padding: 18 }}>
      <div className="flex-between gap-12" style={{ alignItems: 'center' }}>
        <div className="flex gap-12" style={{ alignItems: 'center' }}>
          <svg
            width="86"
            height="54"
            viewBox="0 0 86 54"
            role="img"
            aria-label={`${label}: ${percent}% (${resolvedLevel})`}
          >
            <path
              d="M 9 45 A 34 34 0 0 1 77 45"
              fill="none"
              stroke="#E7EAE5"
              strokeWidth="8"
              strokeLinecap="round"
            />
            <path
              d="M 9 45 A 34 34 0 0 1 77 45"
              fill="none"
              stroke={palette.stroke}
              strokeWidth="8"
              strokeLinecap="round"
              strokeDasharray={circumference}
              strokeDashoffset={dashOffset}
            />
            <text
              x="43"
              y="42"
              textAnchor="middle"
              fill="#27332E"
              fontSize="14"
              fontWeight="700"
              fontFamily="JetBrains Mono, monospace"
            >
              {percent}%
            </text>
          </svg>
          <div>
            <div className="text-sm text-dim" style={{ fontWeight: 600 }}>
              {label}
            </div>
            <div className="mt-8">
              <span className={`badge ${palette.badge}`}>{resolvedLevel} Signal</span>
            </div>
          </div>
        </div>
      </div>
      <p className="text-sm text-faint" style={{ margin: '10px 0 0' }}>
        {note}
      </p>
    </div>
  )
}
