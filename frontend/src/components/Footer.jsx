import { Link } from 'react-router-dom'

export default function Footer() {
  return (
    <footer className="footer">
      <div className="container">
        <div className="footer-grid">
          <div>
            <div className="brand" style={{ marginBottom: 10 }}>
              <span className="brand-mark">₵</span>
              CrowdFundPro
            </div>
            <p className="text-sm text-dim" style={{ maxWidth: 280 }}>
              Secure crowdfunding protected by machine-learning fraud detection,
              blockchain-verified transactions, and keystroke biometric authentication.
            </p>
          </div>
          <div>
            <h4>Explore</h4>
            <Link to="/">Home</Link>
            <Link to="/campaigns">Browse Campaigns</Link>
            <Link to="/create-campaign">Start a Campaign</Link>
            <Link to="/dashboard">My Dashboard</Link>
          </div>
          <div>
            <h4>Account</h4>
            <Link to="/login">Login</Link>
            <Link to="/register">Register</Link>
          </div>
        </div>
        <div className="footer-bottom">
          © {new Date().getFullYear()} CrowdFundPro — Blockchain-verified, AI-protected fundraising.
        </div>
      </div>
    </footer>
  )
}
