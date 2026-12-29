import { useEffect, useRef, useState } from 'react'
import { safeHttpUrl } from '../../utils/safeUrl'

export interface HashChipProps {
  hash: string
  href?: string
  prefixLength?: number
  suffixLength?: number
  copyable?: boolean
  status?: 'verified' | 'pending' | 'neutral'
}

/**
 * Compact monospace hash badge with optional Etherscan link and copy action.
 */
export function HashChip({
  hash,
  href,
  prefixLength = 10,
  suffixLength = 4,
  copyable = true,
  status = 'verified',
}: HashChipProps) {
  const [copied, setCopied] = useState(false)
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => {
    return () => {
      if (timerRef.current) clearTimeout(timerRef.current)
    }
  }, [])

  if (!hash) {
    return <span className="text-sm text-faint">Off-chain</span>
  }

  const shortened =
    hash.length > prefixLength + suffixLength + 2
      ? `${hash.slice(0, prefixLength)}…${hash.slice(-suffixLength)}`
      : hash

  const dotColor =
    status === 'verified'
      ? 'var(--verified-bright)'
      : status === 'pending'
        ? 'var(--pending-bright)'
        : 'var(--text-dim)'

  const handleCopy = async () => {
    try {
      if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(hash)
      }
      setCopied(true)
      if (timerRef.current) clearTimeout(timerRef.current)
      timerRef.current = setTimeout(() => setCopied(false), 1800)
    } catch {
      // Clipboard unavailable in restricted context
    }
  }

  const safeHref = safeHttpUrl(href)

  return (
    <span className="hash-chip" title={hash}>
      <span className="dot" style={{ background: dotColor }} aria-hidden="true" />
      {safeHref ? (
        <a href={safeHref} target="_blank" rel="noopener noreferrer" style={{ textDecoration: 'underline' }}>
          {shortened} ↗
        </a>
      ) : (
        <span>{shortened}</span>
      )}
      {copyable && (
        <button
          type="button"
          onClick={handleCopy}
          aria-label={copied ? 'Hash copied' : 'Copy hash'}
          className="btn-ghost"
          style={{ padding: '1px 5px', fontSize: 11, borderRadius: 5, lineHeight: 1.2 }}
        >
          {copied ? 'Copied' : 'Copy'}
        </button>
      )}
    </span>
  )
}
