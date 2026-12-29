export function SkeletonCard({ lines = 3 }: { lines?: number }) {
  return (
    <div className="glass-card card-pad" aria-hidden="true">
      <div className="flex-between mb-16">
        <div className="skeleton-block" style={{ width: 84, height: 22 }} />
        <div className="skeleton-block" style={{ width: 64, height: 18 }} />
      </div>
      <div className="skeleton-block mb-16" style={{ width: '78%', height: 22 }} />
      {Array.from({ length: lines }).map((_, idx) => (
        <div
          key={idx}
          className="skeleton-block mt-8"
          style={{ width: idx === lines - 1 ? '55%' : '100%', height: 14 }}
        />
      ))}
    </div>
  )
}

export function SkeletonTable({ rows = 4, columns = 5 }: { rows?: number; columns?: number }) {
  return (
    <div className="glass-card card-pad" aria-hidden="true">
      <div className="flex-between mb-16">
        <div className="skeleton-block" style={{ width: 180, height: 20 }} />
        <div className="skeleton-block" style={{ width: 110, height: 20 }} />
      </div>
      {Array.from({ length: rows }).map((_, rIdx) => (
        <div
          key={rIdx}
          style={{
            display: 'grid',
            gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`,
            gap: 12,
            marginTop: rIdx === 0 ? 0 : 12,
          }}
        >
          {Array.from({ length: columns }).map((__, cIdx) => (
            <div key={cIdx} className="skeleton-block" style={{ height: 16 }} />
          ))}
        </div>
      ))}
    </div>
  )
}
