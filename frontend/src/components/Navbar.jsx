import { Link, NavLink, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'

export default function Navbar() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  const handleLogout = async () => {
    await logout()
    navigate('/')
  }

  return (
    <header className="navbar">
      <div className="container navbar-inner">
        <Link to="/" className="brand">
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

        <div className="flex gap-8" style={{ alignItems: 'center' }}>
          {!user ? (
            <>
              <Link to="/login" className="nav-link">Login</Link>
              <Link to="/register" className="btn btn-primary btn-sm">Sign Up</Link>
            </>
          ) : (
            <>
              <span className="text-sm text-dim" style={{ display: 'none' }} />
              <Link to="/dashboard" className="nav-link">👤 {user.username}</Link>
              <button className="btn btn-outline btn-sm" onClick={handleLogout}>Logout</button>
            </>
          )}
        </div>
      </div>
    </header>
  )
}
