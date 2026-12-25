import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import api from '../api'
import { useAuth } from '../context/AuthContext'
import Alert from '../components/Alert'

export default function CreateCampaign() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState({ title: '', description: '', goal_amount: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const needsProfile = Boolean(user && !user.profile_complete && !user.is_admin)

  const update = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      await api.post('/api/campaigns', form)
      navigate('/dashboard', { state: { justSubmitted: true } })
    } catch (err) {
      setError(err.response?.data?.error || 'Could not create campaign.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="container-narrow page-pad">
      <h1>Create a Campaign</h1>
      <p className="text-dim mb-24">Tell the world about your idea and start raising funds.</p>

      <div className="card card-pad">
        {needsProfile && (
          <Alert type="warning">
            <div>
              <strong>Complete your profile first.</strong> Please complete your profile details before submitting a fundraising campaign.{' '}
              <Link to="/dashboard?tab=Profile" style={{ fontWeight: 600, textDecoration: 'underline' }}>
                Go to Profile
              </Link>
            </div>
          </Alert>
        )}
        {error && <Alert type="danger">{error}</Alert>}
        <form onSubmit={submit}>
          <div className="field">
            <label>Campaign Title</label>
            <input required minLength={3} maxLength={150} value={form.title} onChange={update('title')} placeholder="A clear and inspiring title" />
          </div>
          <div className="field">
            <label>Campaign Description</label>
            <textarea required minLength={10} value={form.description} onChange={update('description')} placeholder="Describe your campaign in detail. What problem are you solving? How will funds be used?" />
          </div>
          <div className="field">
            <label>Fundraising Goal (₹)</label>
            <input type="number" min="100" max="10000000" step="1" required value={form.goal_amount} onChange={update('goal_amount')} placeholder="e.g. 50000" />
            <div className="field-hint">Goal between ₹100 and ₹1,00,00,000.</div>
          </div>

          <div className="alert alert-info">
            <strong>Admin review required.</strong> Every campaign is checked by our admin
            team before it goes live to donors — this usually takes less than a day.
            Once approved, all donations to your campaign are automatically screened by
            our ML fraud-detection system and recorded on the blockchain.
          </div>

          <button type="submit" className="btn btn-primary btn-block" disabled={busy || needsProfile}>
            {busy && <span className="spinner" />} {busy ? 'Submitting…' : 'Submit for Review'}
          </button>
        </form>
      </div>
    </div>
  )
}
