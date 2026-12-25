import { useState } from 'react'
import { Link, NavLink, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'

export default function Navbar() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [menuOpen, setMenuOpen] = useState(false)

  const handleLogout = async () => {
    setMenuOpen(false)
    await logout()
    navigate('/')
  }

  const close = () => setMenuOpen(false)

  return (
    <header className="navbar">
      <div className="container navbar-inner">
        <Link to="/" className="brand" onClick={close}>
          <span className="brand-mark">₵</span>
          CrowdFundPro
        </Link>

        <nav className="nav-links">
          <NavLink to="/" end className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>Home</NavLink>
          <NavLink to="/campaigns" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>Browse Campaigns</NavLink>
          {user && (
            <NavLink to="/create-campaign" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>+ New Campaign</NavLink>
          )}
          {user && (
            <NavLink to="/dashboard" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>Dashboard</NavLink>
          )}
          {user?.is_admin && (
            <NavLink to="/admin" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>⚡ Admin Panel</NavLink>
          )}
        </nav>

        <div className="flex gap-8 nav-desktop-actions" style={{ alignItems: 'center' }}>
          {!user ? (
            <>
              <Link to="/login" className="nav-link">Login</Link>
              <Link to="/register" className="btn btn-primary btn-sm">Sign Up</Link>
            </>
          ) : (
            <>
              <Link to="/dashboard" className="nav-link">👤 {user.username}</Link>
              <button className="btn btn-outline btn-sm" onClick={handleLogout}>Logout</button>
            </>
          )}
        </div>

        <button
          type="button"
          className="nav-toggle"
          aria-label="Toggle navigation menu"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((o) => !o)}
        >
          {menuOpen ? '✕' : '☰'}
        </button>
      </div>

      {menuOpen && (
        <div className="mobile-menu">
          <NavLink to="/" end onClick={close}>Home</NavLink>
          <NavLink to="/campaigns" onClick={close}>Browse Campaigns</NavLink>
          {user && <NavLink to="/create-campaign" onClick={close}>+ New Campaign</NavLink>}
          {user && <NavLink to="/dashboard" onClick={close}>Dashboard ({user.username})</NavLink>}
          {user?.is_admin && <NavLink to="/admin" onClick={close}>⚡ Admin Panel</NavLink>}
          {!user ? (
            <>
              <NavLink to="/login" onClick={close}>Login</NavLink>
              <NavLink to="/register" onClick={close}>Sign Up</NavLink>
            </>
          ) : (
            <button type="button" className="btn-ghost" onClick={handleLogout}>Logout</button>
          )}
        </div>
      )}
    </header>
  )
}
