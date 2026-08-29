export default function Alert({ type = 'info', children }) {
  if (!children) return null
  const icons = { success: '✓', warning: '⚠', danger: '⛔', info: 'ℹ' }
  return (
    <div className={`alert alert-${type}`}>
      <span>{icons[type] || 'ℹ'}</span>
      <div>{children}</div>
    </div>
  )
}
