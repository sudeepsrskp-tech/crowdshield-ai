import type { ReactNode } from 'react'
import { SkeletonCard } from './ui/Skeleton'

interface LoadingStateProps {
  message?: string
  variant?: 'spinner' | 'skeleton'
}

export function LoadingState({ message = 'Loading…', variant = 'spinner' }: LoadingStateProps) {
  if (variant === 'skeleton') {
    return (
      <div className="grid-3" role="status" aria-live="polite" aria-label={message}>
        <SkeletonCard />
        <SkeletonCard />
        <SkeletonCard />
      </div>
    )
  }

  return (
    <div
      className="glass-card flex flex-col items-center justify-center py-12 px-6 text-center text-dim"
      role="status"
      aria-live="polite"
    >
      <div
        className="mb-3 h-6 w-6 rounded-full border-2 border-slate-700 border-t-cyan-glow animate-spin"
        aria-hidden="true"
      />
      <p className="text-sm m-0">{message}</p>
    </div>
  )
}

interface EmptyStateProps {
  icon?: string
  title?: string
  message: string
  action?: ReactNode
}

export function EmptyState({ icon = '📭', title, message, action }: EmptyStateProps) {
  return (
    <div className="empty-state glass-card py-12 px-6 text-center">
      <div className="icon" aria-hidden="true">{icon}</div>
      {title && <h3 className="text-base font-semibold text-ink mb-2">{title}</h3>}
      <p className="text-sm text-dim m-0">{message}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

interface ErrorStateProps {
  message: string
  onRetry?: () => void
}

export function ErrorState({ message, onRetry }: ErrorStateProps) {
  return (
    <div className="alert alert-danger flex items-center justify-between gap-4" role="alert">
      <div>{message}</div>
      {onRetry && (
        <button type="button" className="btn btn-outline btn-sm shrink-0" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  )
}
