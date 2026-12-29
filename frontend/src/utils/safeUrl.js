/**
 * Validate external link URLs so javascript:, data:, or non-http(s) URIs can never render in hrefs.
 */
export function safeHttpUrl(rawUrl) {
  if (typeof rawUrl !== 'string') return undefined
  const trimmed = rawUrl.trim()
  if (!trimmed) return undefined
  try {
    const parsed = new URL(trimmed)
    if (parsed.protocol === 'https:' || parsed.protocol === 'http:') {
      return parsed.href
    }
    return undefined
  } catch {
    return undefined
  }
}
