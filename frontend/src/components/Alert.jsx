export default function Alert({ type = 'info', role, children }) {
  if (!children) return null
  const icons = { success: '✓', warning: '⚠', danger: '⛔', info: 'ℹ' }
  const effectiveRole = role ?? (type === 'danger' || type === 'warning' ? 'alert' : 'status')
  return (
    <div className={`alert alert-${type}`} role={effectiveRole}>
      <span aria-hidden="true">{icons[type] || 'ℹ'}</span>
      <div>{children}</div>
    </div>
  )
}
