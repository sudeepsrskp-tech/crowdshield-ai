import { useEffect, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import api from '../api'
import { useAuth } from '../context/AuthContext'
import Alert from '../components/Alert'
import SandboxCheckoutModal from '../components/SandboxCheckoutModal'
import { formatInr, formatCampaignAmount, formatDonationAmount } from '../utils/currency'
import { DEFAULT_PAYMENT_METHODS, openRazorpayCheckout } from '../utils/razorpay'

const PRESET_AMOUNTS = [100, 500, 1000, 2500, 5000]

const USER_REASON_LABELS = {
  UNUSUAL_DONATION_AMOUNT: 'Unusual donation amount',
  UNUSUAL_DONATION_FREQUENCY: 'Multiple donations in a short window',
  REPEATED_PAYMENT_FAILURES: 'Recent payment failures on account',
  RAPID_ACCOUNT_CHANGES: 'Recent account changes',
  RAPID_CAMPAIGN_CHANGES: 'Recent campaign updates',
  VERIFIED_PAYMENT_DISPUTE: 'Payment provider dispute check',
  ML_ANOMALY_PATTERN: 'Automated pattern check',
}

const METHOD_SHORT_LABELS = {
  upi: 'UPI',
  card: 'Card',
  netbanking: 'Netbanking',
  wallet: 'Wallet',
  legacy: 'Legacy',
}

export default function CampaignDetail() {
  const { id } = useParams()
  const { user } = useAuth()
  const [campaign, setCampaign] = useState(null)
  const [donations, setDonations] = useState([])
  const [etherscanBase, setEtherscanBase] = useState('https://sepolia.etherscan.io/tx/')
  const [paymentConfig, setPaymentConfig] = useState(null)
  const [paymentMethod, setPaymentMethod] = useState('upi')
  const [amount, setAmount] = useState('')
  const [busy, setBusy] = useState(false)
  const [sandboxOrder, setSandboxOrder] = useState(null)
  const [result, setResult] = useState(null)
  const [paymentNotice, setPaymentNotice] = useState(null)
  const [error, setError] = useState('')

  const load = () => {
    api.get(`/api/campaigns/${id}`).then(({ data }) => {
      setCampaign(data.campaign)
      setDonations(data.donations)
      if (data.etherscan_base) setEtherscanBase(data.etherscan_base)
      setError('')
    }).catch((err) => setError(err.response?.data?.error || 'Campaign not found.'))
  }

  useEffect(() => {
    load()
    api.get('/api/payments/config')
      .then(({ data }) => {
        setPaymentConfig(data)
        const methods = data?.supported_methods || DEFAULT_PAYMENT_METHODS
        if (methods.length && !methods.some((m) => m.id === paymentMethod)) {
          setPaymentMethod(methods[0].id)
        }
      })
      .catch(() => {
        setPaymentConfig(null)
      })
  }, [id])

  const methods = paymentConfig?.supported_methods?.length
    ? paymentConfig.supported_methods
    : DEFAULT_PAYMENT_METHODS
  const activeMethod = methods.find((m) => m.id === paymentMethod) || methods[0]
  const gatewayUnconfigured = paymentConfig !== null && paymentConfig.configured === false

  const completeVerifiedPayment = async (providerResp, method) => {
    try {
      const verifyRes = await api.post('/api/payments/verify', {
        razorpay_order_id: providerResp?.razorpay_order_id,
        razorpay_payment_id: providerResp?.razorpay_payment_id,
        razorpay_signature: providerResp?.razorpay_signature,
        payment_method: method,
      })
      if (verifyRes.status === 202 || verifyRes.data?.status === 'pending') {
        setPaymentNotice({
          type: 'info',
          text: verifyRes.data?.message || 'Payment is still pending confirmation from your provider. Check your Dashboard for live status.',
        })
      } else {
        setResult(verifyRes.data)
        setAmount('')
      }
      load()
    } catch (verifyErr) {
      setError(verifyErr.response?.data?.error || 'Could not verify payment with provider. Check your Dashboard payment history.')
    } finally {
      setSandboxOrder(null)
      setBusy(false)
    }
  }

  const handleCheckoutCancel = async (orderId) => {
    try {
      await api.post('/api/payments/cancel', { order_id: orderId })
    } catch {
      // Best-effort cancellation sync
    } finally {
      setSandboxOrder(null)
      setPaymentNotice({
        type: 'warning',
        text: 'Checkout was cancelled before payment completed. No amount was charged.',
      })
      setBusy(false)
    }
  }

  const handleCheckoutFailure = async (orderId, failResp) => {
    const reasonCode = failResp?.error?.code || 'PAYMENT_FAILED'
    const description = failResp?.error?.description || failResp?.error_description || 'Payment failed inside checkout.'
    try {
      await api.post('/api/payments/failure', {
        order_id: orderId,
        razorpay_payment_id: failResp?.error?.metadata?.payment_id || failResp?.razorpay_payment_id,
        reason_code: reasonCode,
        description,
      })
    } catch {
      // Keep UI feedback even if failure sync fails
    } finally {
      setSandboxOrder(null)
      setError(`Payment failed: ${description} You can try again or choose another INR payment method.`)
      setBusy(false)
    }
  }

  const handleSandboxOutcome = async (outcome) => {
    if (!sandboxOrder) return
    const orderId = sandboxOrder.order_id
    const method = sandboxOrder.payment_method || paymentMethod
    try {
      const { data: simData } = await api.post('/api/payments/sandbox/simulate', {
        order_id: orderId,
        payment_method: method,
        outcome,
      })
      if (outcome === 'failed' || simData.status === 'failed') {
        await handleCheckoutFailure(orderId, simData)
        return
      }
      await completeVerifiedPayment(simData, method)
    } catch (simErr) {
      setSandboxOrder(null)
      setError(simErr.response?.data?.error || 'Could not process demo payment outcome.')
      setBusy(false)
    }
  }

  const donate = async (e) => {
    e.preventDefault()
    setError('')
    setResult(null)
    setPaymentNotice(null)
    if (gatewayUnconfigured) {
      setError(paymentConfig.configuration_message || 'Payment gateway is not configured yet.')
      return
    }
    setBusy(true)
    let createdOrderId = null
    try {
      const { data: orderData } = await api.post('/api/payments/create-order', {
        campaign_id: Number(id),
        amount: parseFloat(amount),
        payment_method: paymentMethod,
        currency: 'INR',
      })
      createdOrderId = orderData.order_id

      if (orderData.sandbox || paymentConfig?.sandbox) {
        setSandboxOrder(orderData)
        return
      }

      await openRazorpayCheckout(orderData, {
        onSuccess: (providerResp) => completeVerifiedPayment({
          razorpay_order_id: providerResp?.razorpay_order_id || orderData.order_id,
          razorpay_payment_id: providerResp?.razorpay_payment_id,
          razorpay_signature: providerResp?.razorpay_signature,
        }, paymentMethod),
        onCancel: () => handleCheckoutCancel(orderData.order_id),
        onFailure: (failResp) => handleCheckoutFailure(orderData.order_id, failResp),
      })
    } catch (err) {
      if (createdOrderId && !err.response) {
        try {
          await api.post('/api/payments/cancel', { order_id: createdOrderId })
        } catch {
          // Ignore secondary cleanup error
        }
      }
      setError(err.response?.data?.error || err.message || 'Could not start checkout. Please try again.')
      setBusy(false)
    }
  }

  if (error && !campaign) return <div className="container page-pad"><Alert type="danger">{error}</Alert></div>
  if (!campaign) return <div className="container page-pad text-center text-dim">Loading…</div>

  const canDonate = campaign.status === 'approved' && campaign.is_active && !campaign.is_funded
  const statusBadge = campaign.status !== 'approved'
    ? { cls: campaign.status === 'rejected' ? 'badge-danger' : 'badge-pending', text: campaign.status }
    : !campaign.is_active
      ? { cls: 'badge-neutral', text: 'Hidden by Admin' }
      : campaign.is_funded
        ? { cls: 'badge-neutral', text: 'Funded' }
        : { cls: 'badge-verified', text: 'Active Campaign' }

  return (
    <div className="container page-pad">
      <div className="detail-grid">
        {/* Left: campaign info + donation history */}
        <div>
          <span className={`badge ${statusBadge.cls}`}>
            {statusBadge.text}
          </span>
          <h1 style={{ marginTop: 12 }}>{campaign.title}</h1>
          <p className="text-dim">by {campaign.creator_name} · {new Date(campaign.created_at).toLocaleDateString()}</p>
          <p style={{ marginTop: 18, lineHeight: 1.7, whiteSpace: 'pre-line' }}>{campaign.description}</p>

          <h3 className="mt-32" style={{ fontSize: 18 }}>Recent Donations ({donations.length})</h3>
          {donations.length === 0 && <p className="text-faint text-sm">No donations yet — be the first.</p>}
          <div className="ledger-stack mt-16">
            {donations.map((d) => (
              <div className="ledger-block" key={d.id}>
                <div className="ledger-block-left">
                  <div className={`ledger-icon ${d.is_suspicious ? 'pending' : ''}`}>
                    {d.is_suspicious ? '⚠' : '✓'}
                  </div>
                  <div>
                    <div className="ledger-title">
                      {d.donor_name}{' '}
                      {d.payment_method && (
                        <span className="badge badge-neutral" style={{ marginLeft: 6, fontSize: 11 }}>
                          {METHOD_SHORT_LABELS[d.payment_method] || String(d.payment_method).toUpperCase()}
                        </span>
                      )}
                    </div>
                    <div className="ledger-sub">
                      {d.tx_hash ? (
                        <a href={`${etherscanBase}${d.tx_hash}`} target="_blank" rel="noreferrer" style={{ textDecoration: 'underline' }}>
                          {d.tx_hash.slice(0, 18)}… ↗
                        </a>
                      ) : 'off-chain'} · {new Date(d.donated_at).toLocaleString()}
                    </div>
                  </div>
                </div>
                <div className="ledger-amount">{formatDonationAmount(d, null)}</div>
              </div>
            ))}
          </div>
        </div>

        {/* Right: donate card */}
        <div className="card card-pad" style={{ position: 'sticky', top: 92 }}>
          <div className="stat-num">{formatCampaignAmount(campaign, 'current')}</div>
          <div className="text-sm text-dim mb-16">raised of {formatCampaignAmount(campaign, 'goal')} goal</div>
          <div className="progress mb-16"><div className="progress-fill" style={{ width: `${campaign.progress}%` }} /></div>
          <div className="text-sm text-dim mb-24">{campaign.progress}% funded · {campaign.donation_count ?? donations.length} donation{(campaign.donation_count ?? donations.length) === 1 ? '' : 's'}</div>

          {result && (
            <Alert type={result.is_suspicious ? 'warning' : 'success'}>
              {result.is_suspicious ? (
                <div>
                  <div>
                    Thank you — your {formatInr(result.amount, null)} donation was verified and queued for routine review (Risk: {result.risk_level || 'Medium'}).
                  </div>
                  {result.reason_codes?.length > 0 && (
                    <div className="text-sm mt-8">
                      Checks noted: {result.reason_codes.map((c) => USER_REASON_LABELS[c] || c).join(', ')}. No action is needed from you.
                    </div>
                  )}
                </div>
              ) : (
                `Thank you! ${formatInr(result.amount, null)} donation verified via ${(result.payment_method || paymentMethod).toUpperCase()}.`
              )}
              {result.blockchain?.success && result.blockchain?.tx_hash && (
                <div className="mt-8 text-sm">
                  🔗 Confirmed on-chain:{' '}
                  <a href={result.blockchain.etherscan_url} target="_blank" rel="noreferrer" style={{ textDecoration: 'underline' }}>
                    View on Etherscan ↗
                  </a>
                </div>
              )}
              {result.blockchain && !result.blockchain.success && (
                <div className="mt-8 text-sm">Saved to database. Blockchain record off-chain ({result.blockchain.error || 'not configured'}).</div>
              )}
            </Alert>
          )}
          {paymentNotice && <Alert type={paymentNotice.type}>{paymentNotice.text}</Alert>}
          {error && <Alert type="danger">{error}</Alert>}

          {campaign.is_funded ? (
            <div className="alert alert-info">This campaign has reached its goal. Donations are now closed, but the campaign stays visible for transparency.</div>
          ) : !canDonate ? (
            <div className="alert alert-warning">This campaign is currently {campaign.status !== 'approved' ? `(${campaign.status})` : 'inactive'} and not accepting donations yet.</div>
          ) : !user ? (
            <div>
              <p className="text-sm text-dim mb-16">Sign in to donate to this campaign.</p>
              <Link to="/login" className="btn btn-primary btn-block">Log In to Donate</Link>
            </div>
          ) : !user.profile_complete && !user.is_admin ? (
            <div>
              <Alert type="warning">Complete your profile information before donating to campaigns.</Alert>
              <Link to="/dashboard?tab=Profile" className="btn btn-primary btn-block">Complete Profile to Donate</Link>
            </div>
          ) : (
            <form onSubmit={donate}>
              {gatewayUnconfigured && (
                <Alert type="warning">
                  {paymentConfig.configuration_message || 'Payment gateway credentials are missing. Contact the site administrator to enable INR payments.'}
                </Alert>
              )}

              <div className="field">
                <label>
                  Payment Method (INR · {paymentConfig?.sandbox ? 'Demo Sandbox · ₹0 Real Money' : 'Razorpay'})
                </label>
                {paymentConfig?.sandbox && (
                  <div className="alert alert-info text-sm" style={{ marginBottom: 10 }}>
                    Demo Sandbox Mode is active — donations use simulated INR transactions with zero real money.
                  </div>
                )}
                <div className="preset-row" role="radiogroup" aria-label="Payment method">
                  {methods.map((m) => (
                    <button
                      key={m.id}
                      type="button"
                      role="radio"
                      aria-checked={paymentMethod === m.id}
                      className={`btn btn-sm ${paymentMethod === m.id ? 'btn-primary' : 'btn-outline'}`}
                      onClick={() => setPaymentMethod(m.id)}
                    >
                      {METHOD_SHORT_LABELS[m.id] || m.label}
                    </button>
                  ))}
                </div>
                {activeMethod && (
                  <div className="field-hint">{activeMethod.description}</div>
                )}
              </div>

              <div className="preset-row">
                {PRESET_AMOUNTS.map((preset) => (
                  <button
                    key={preset}
                    type="button"
                    className={`btn btn-sm ${Number(amount) === preset ? 'btn-primary' : 'btn-outline'}`}
                    onClick={() => setAmount(String(preset))}
                  >
                    {formatInr(preset, 0)}
                  </button>
                ))}
              </div>
              <div className="field">
                <label>Donation Amount (₹)</label>
                <input type="number" min="1" max="10000000" step="0.01" required value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="e.g. 500" />
              </div>
              <button type="submit" className="btn btn-verified btn-block" disabled={busy || gatewayUnconfigured}>
                {busy && <span className="spinner" />}{' '}
                {busy
                  ? 'Processing Checkout…'
                  : paymentConfig?.sandbox
                    ? `Simulate ${METHOD_SHORT_LABELS[paymentMethod] || 'Demo'} Payment`
                    : `Pay with ${METHOD_SHORT_LABELS[paymentMethod] || 'Razorpay'}`}
              </button>
              <div className="security-note">
                <span>🛡</span>
                <span>Orders are created server-side in INR and verified via HMAC signature before recording. Card numbers, CVVs, and UPI PINs never reach our server. Every verified donation is ML-screened and recorded on Ethereum.</span>
              </div>
            </form>
          )}
        </div>
      </div>

      <SandboxCheckoutModal
        order={sandboxOrder}
        onOutcome={handleSandboxOutcome}
        onCancel={() => sandboxOrder && handleCheckoutCancel(sandboxOrder.order_id)}
      />
    </div>
  )
}
