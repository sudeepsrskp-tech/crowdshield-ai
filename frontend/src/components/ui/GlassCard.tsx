import type { ReactNode } from 'react'

export interface GlassCardProps {
  title?: string
  subtitle?: string
  badge?: ReactNode
  headerAction?: ReactNode
  interactive?: boolean
  padded?: boolean
  className?: string
  children: ReactNode
}

/**
 * Reusable pure white elevated fintech card surface with optional header, badge, and action slot.
 */
export function GlassCard({
  title,
  subtitle,
  badge,
  headerAction,
  interactive = false,
  padded = true,
  className = '',
  children,
}: GlassCardProps) {
  const hasHeader = Boolean(title || subtitle || badge || headerAction)

  return (
    <section
      className={`glass-card ${interactive ? 'glass-card-interactive' : ''} ${padded ? 'card-pad' : ''} ${className}`.trim()}
    >
      {hasHeader && (
        <header className="flex-between gap-12 mb-16" style={{ flexWrap: 'wrap', alignItems: 'flex-start' }}>
          <div>
            <div className="flex gap-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
              {title && <h3 style={{ margin: 0, fontSize: 17 }}>{title}</h3>}
              {badge}
            </div>
            {subtitle && (
              <p className="text-sm text-dim" style={{ margin: '4px 0 0' }}>
                {subtitle}
              </p>
            )}
          </div>
          {headerAction && <div>{headerAction}</div>}
        </header>
      )}
      {children}
    </section>
  )
}
