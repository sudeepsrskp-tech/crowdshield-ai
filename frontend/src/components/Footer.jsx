import { Link } from 'react-router-dom'

export default function Footer() {
  return (
    <footer className="footer">
      <div className="container">
        <div className="footer-grid">
          <div>
            <div className="brand" style={{ marginBottom: 10 }}>
              <span className="brand-mark" aria-hidden="true">₹</span>
              <span>CrowdShield AI</span>
            </div>
            <p className="text-sm text-dim" style={{ maxWidth: 320, lineHeight: 1.6 }}>
              Intelligent crowdfunding trust platform combining keystroke biometric screening,
              Isolation Forest anomaly signals, Sepolia blockchain receipts, and human-approved AI review.
            </p>
          </div>
          <div>
            <h4>Platform</h4>
            <Link to="/">Home</Link>
            <Link to="/campaigns">Browse Campaigns</Link>
            <Link to="/create-campaign">Start a Campaign</Link>
            <Link to="/dashboard">User Dashboard</Link>
          </div>
          <div>
            <h4>Account & Security</h4>
            <Link to="/login">Sign In</Link>
            <Link to="/register">Create Account</Link>
            <Link to="/admin">Admin Oversight</Link>
            <Link to="/admin/investigations">AI Intelligence Centre</Link>
          </div>
        </div>
        <div className="footer-bottom">
          © {new Date().getFullYear()} CrowdShield AI — Server-verified INR payments, transparent risk triage, and Sepolia ledger accountability.
        </div>
      </div>
    </footer>
  )
}
