import { useState, type ReactNode } from 'react'

export interface SidebarNavItem {
  id: string
  label: string
  icon?: string
  badge?: number | string
}

export interface DashboardSidebarProps {
  title?: string
  subtitle?: string
  items: SidebarNavItem[]
  activeId: string
  onSelect: (id: string) => void
  children: ReactNode
}

/**
 * Responsive collapsible sidebar workspace layout for user, admin, and AI workspaces.
 */
export function DashboardSidebar({
  title = 'Workspace',
  subtitle,
  items,
  activeId,
  onSelect,
  children,
}: DashboardSidebarProps) {
  const [collapsed, setCollapsed] = useState(false)

  return (
    <div className={`dash-grid ${collapsed ? 'dash-grid-collapsed' : ''}`}>
      <aside
        aria-label={title}
        className="glass-card dash-nav"
        style={{ padding: collapsed ? 12 : 14 }}
      >
        <div className="flex-between gap-8 mb-16" style={{ padding: '4px 4px 8px', borderBottom: '1px solid var(--line)' }}>
          {!collapsed && (
            <div style={{ minWidth: 0 }}>
              <div style={{ fontWeight: 700, fontSize: 13.5, color: 'var(--ink)' }}>{title}</div>
              {subtitle && <div className="text-sm text-faint">{subtitle}</div>}
            </div>
          )}
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-expanded={!collapsed}
            onClick={() => setCollapsed((prev) => !prev)}
            style={{ padding: '4px 8px', marginLeft: collapsed ? 'auto' : 0 }}
          >
            {collapsed ? '»' : '«'}
          </button>
        </div>

        <nav className="flex-col gap-8">
          {items.map((item) => {
            const isActive = item.id === activeId
            return (
              <button
                key={item.id}
                type="button"
                aria-current={isActive ? 'page' : undefined}
                title={collapsed ? item.label : undefined}
                className={`dash-nav-item ${isActive ? 'active' : ''}`}
                onClick={() => onSelect(item.id)}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: collapsed ? 'center' : 'space-between',
                  gap: 10,
                }}
              >
                <span className="flex gap-8" style={{ alignItems: 'center' }}>
                  {item.icon && <span aria-hidden="true">{item.icon}</span>}
                  {!collapsed && <span>{item.label}</span>}
                </span>
                {!collapsed && item.badge !== undefined && Number(item.badge) > 0 && (
                  <span className="badge badge-cyan">{item.badge}</span>
                )}
              </button>
            )
          })}
        </nav>
      </aside>

      <div style={{ minWidth: 0 }}>{children}</div>
    </div>
  )
}
