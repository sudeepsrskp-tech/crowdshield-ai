export interface PaginationBarProps {
  page: number
  pageSize: number
  totalItems: number
  onPageChange: (nextPage: number) => void
}

/**
 * Clean client-side pagination controls for dashboards and admin audit tables.
 */
export function PaginationBar({
  page,
  pageSize,
  totalItems,
  onPageChange,
}: PaginationBarProps) {
  if (totalItems <= pageSize) return null

  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize))
  const safePage = Math.max(1, Math.min(page, totalPages))
  const start = (safePage - 1) * pageSize + 1
  const end = Math.min(totalItems, safePage * pageSize)

  return (
    <div className="flex-between gap-12 mt-16" style={{ flexWrap: 'wrap' }}>
      <span className="text-sm text-dim mono">
        Showing {start}–{end} of {totalItems}
      </span>
      <div className="flex gap-8" style={{ alignItems: 'center' }}>
        <button
          type="button"
          className="btn btn-outline btn-sm"
          disabled={safePage <= 1}
          onClick={() => onPageChange(safePage - 1)}
        >
          Previous
        </button>
        <span className="text-sm mono text-dim">
          Page {safePage} / {totalPages}
        </span>
        <button
          type="button"
          className="btn btn-outline btn-sm"
          disabled={safePage >= totalPages}
          onClick={() => onPageChange(safePage + 1)}
        >
          Next
        </button>
      </div>
    </div>
  )
}
