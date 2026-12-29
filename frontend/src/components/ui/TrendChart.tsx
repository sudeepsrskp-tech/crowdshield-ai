import { useState } from 'react'

export interface TrendPoint {
  label: string
  value: number
  flagged?: boolean
}

export interface TrendChartProps {
  title: string
  points: TrendPoint[]
  formatValue?: (val: number) => string
  emptyMessage?: string
}

/**
 * Lightweight zero-dependency bar telemetry chart with keyboard/hover focus readout.
 */
export function TrendChart({
  title,
  points,
  formatValue = (v) => v.toLocaleString('en-IN'),
  emptyMessage = 'No telemetry data recorded yet.',
}: TrendChartProps) {
  const [activeIndex, setActiveIndex] = useState<number | null>(null)
  const visible = points.slice(-8)
  const maxValue = visible.length ? Math.max(...visible.map((p) => p.value), 1) : 1
  const activePoint = activeIndex !== null ? visible[activeIndex] : null

  return (
    <div className="glass-card card-pad" style={{ padding: 20 }}>
      <div className="flex-between gap-12 mb-16" style={{ flexWrap: 'wrap' }}>
        <h3 style={{ margin: 0, fontSize: 16 }}>{title}</h3>
        <span className="text-sm mono" style={{ color: 'var(--cyan-2)' }}>
          {activePoint ? `${activePoint.label}: ${formatValue(activePoint.value)}` : `${visible.length} periods`}
        </span>
      </div>

      {visible.length === 0 ? (
        <p className="text-sm text-faint" style={{ margin: 0 }}>{emptyMessage}</p>
      ) : (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: `repeat(${visible.length}, minmax(0, 1fr))`,
            gap: 10,
            alignItems: 'end',
            height: 150,
            paddingTop: 12,
          }}
        >
          {visible.map((pt, idx) => {
            const pct = Math.max(8, Math.round((pt.value / maxValue) * 100))
            const fill = pt.flagged
              ? 'linear-gradient(180deg, #E8B65A, #A62C3B)'
              : 'linear-gradient(180deg, #6F927D, #245746)'
            return (
              <button
                key={`${pt.label}-${idx}`}
                type="button"
                onMouseEnter={() => setActiveIndex(idx)}
                onFocus={() => setActiveIndex(idx)}
                onMouseLeave={() => setActiveIndex(null)}
                onBlur={() => setActiveIndex(null)}
                aria-label={`${pt.label}: ${formatValue(pt.value)}${pt.flagged ? ' (flagged)' : ''}`}
                style={{
                  background: 'transparent',
                  border: 'none',
                  padding: 0,
                  height: '100%',
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'flex-end',
                  alignItems: 'center',
                  gap: 8,
                  cursor: 'pointer',
                }}
              >
                <div
                  style={{
                    width: '100%',
                    maxWidth: 34,
                    height: `${pct}%`,
                    borderRadius: '8px 8px 4px 4px',
                    background: fill,
                    opacity: activeIndex === null || activeIndex === idx ? 1 : 0.6,
                    transition: 'opacity .15s ease, height .25s ease',
                  }}
                />
                <span className="mono text-faint" style={{ fontSize: 11, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: '100%' }}>
                  {pt.label}
                </span>
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}
