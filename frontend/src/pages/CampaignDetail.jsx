import { useCallback, useEffect, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import api from '../api'
import { useAuth } from '../context/AuthContext'
import Alert from '../components/Alert'
import { CampaignDeleteButton, CampaignDeleteModal } from '../components/CampaignDeleteControl'
import SandboxCheckoutModal from '../components/SandboxCheckoutModal'
import { useCampaignDelete } from '../hooks/useCampaignDelete'
import { ErrorState } from '../components/StateView'
import { DonationReceiptModal } from '../components/dashboard/DonationReceiptModal'
import { GlassCard } from '../components/ui/GlassCard'
import { HashChip } from '../components/ui/HashChip'
import { PaginationBar } from '../components/ui/PaginationBar'
import { SkeletonCard } from '../components/ui/Skeleton'
import { useToast } from '../components/ui/ToastProvider'
import { getCampaignMedia } from '../utils/campaignMedia'
import { formatInr, formatCampaignAmount, formatDonationAmount } from '../utils/currency'
import { DEFAULT_PAYMENT_METHODS, openRazorpayCheckout } from '../utils/razorpay'
import { safeHttpUrl } from '../utils/safeUrl'

const PRESET_AMOUNTS = [100, 500, 1000, 2500, 5000]
const LEDGER_PAGE_SIZE = 6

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
  const { showToast } = useToast()

  const [campaign, setCampaign] = useState(null)
  const [donations, setDonations] = useState([])
  const [etherscanBase, setEtherscanBase] = useState('https://sepolia.etherscan.io/tx/')
  const [paymentConfig, setPaymentConfig] = useState(null)
  const [paymentMethod, setPaymentMethod] = useState('upi')
  const [amount, setAmount] = useState('')
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [sandboxOrder, setSandboxOrder] = useState(null)
  const [result, setResult] = useState(null)
  const [paymentNotice, setPaymentNotice] = useState(null)
  const [error, setError] = useState('')
  const [deletedBanner, setDeletedBanner] = useState('')
  const [ledgerPage, setLedgerPage] = useState(1)
  const [activeReceipt, setActiveReceipt] = useState(null)

  const deleteController = useCampaignDelete({
    onSuccess: (_camp, res, mode) => {
      const msg = res.message || (mode === 'archive' ? 'Campaign archived.' : 'Campaign deleted.')
      showToast({
        type: 'success',
        title: mode === 'archive' ? 'Campaign archived' : 'Campaign deleted',
        message: msg,
      })
      if (res.action === 'archived') {
        setCampaign((prev) => (prev ? { ...prev, is_active: false, can_archive: false } : prev))
        setPaymentNotice({ type: 'info', text: msg })
      } else {
        setDeletedBanner(msg)
        setCampaign(null)
      }
    },
    onError: (message) => {
      setError(message)
      showToast({ type: 'danger', title: 'Action blocked', message })
    },
  })

  const load = useCallback(() => {
    setLoading(true)
    api.get(`/api/campaigns/${id}`)
      .then(({ data }) => {
        setCampaign(data.campaign)
        setDonations(Array.isArray(data.donations) ? data.donations : [])
        if (data.etherscan_base) setEtherscanBase(data.etherscan_base)
        setError('')
      })
      .catch((err) => setError(err.response?.data?.error || 'Campaign not found.'))
      .finally(() => setLoading(false))
  }, [id])

  useEffect(() => {
    setLedgerPage(1)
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
  }, [id, load])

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
        const pendingMsg =
          verifyRes.data?.message ||
          'Payment is still pending confirmation from your provider. Check your Dashboard for live status.'
        setPaymentNotice({ type: 'info', text: pendingMsg })
        showToast({ type: 'info', title: 'Payment pending', message: pendingMsg })
      } else {
        setResult(verifyRes.data)
        setAmount('')
        showToast({
          type: verifyRes.data?.is_suspicious ? 'warning' : 'success',
          title: 'Donation verified',
          message: `${formatInr(verifyRes.data?.amount, null)} verified via ${(verifyRes.data?.payment_method || method).toUpperCase()}.`,
        })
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

  if (loading && !campaign) {
    return (
      <div className="container page-pad" role="status" aria-label="Loading campaign details">
        <div className="detail-grid">
          <div className="flex-col gap-16">
            <SkeletonCard lines={4} />
            <SkeletonCard lines={3} />
          </div>
          <SkeletonCard lines={5} />
        </div>
      </div>
    )
  }

  if (deletedBanner) {
    return (
      <div className="container page-pad">
        <Alert type="success">{deletedBanner}</Alert>
        <div className="flex gap-12 mt-16">
          <Link to="/dashboard?tab=My+Campaigns" className="btn btn-primary btn-sm">My Campaigns</Link>
          <Link to="/campaigns" className="btn btn-outline btn-sm">Browse Campaigns</Link>
        </div>
      </div>
    )
  }

  if (error && !campaign) {
    return (
      <div className="container page-pad">
        <div className="mb-16">
          <Link to="/campaigns" className="btn btn-outline btn-sm">← Back to Campaigns</Link>
        </div>
        <ErrorState message={error} onRetry={load} />
      </div>
    )
  }

  if (!campaign) return null

  const canDonate = campaign.status === 'approved' && campaign.is_active && !campaign.is_funded
  const progressPct = Math.max(0, Math.min(100, Number(campaign.progress || 0)))
  const visibleDonations = donations.slice((ledgerPage - 1) * LEDGER_PAGE_SIZE, ledgerPage * LEDGER_PAGE_SIZE)

  const statusBadge = campaign.status !== 'approved'
    ? { cls: campaign.status === 'rejected' ? 'badge-danger' : 'badge-pending', text: campaign.status }
    : !campaign.is_active
      ? { cls: 'badge-neutral', text: 'Archived / Inactive' }
      : campaign.is_funded
        ? { cls: 'badge-violet', text: 'Funded' }
        : { cls: 'badge-verified', text: 'Active Campaign' }

  const openReceiptForLatest = () => {
    if (!result) return
    setActiveReceipt({
      id: result.donation_id || 0,
      campaign_id: campaign.id,
      campaign_title: campaign.title,
      amount: result.amount,
      amount_inr: result.amount,
      currency: result.currency || 'INR',
      payment_method: result.payment_method || paymentMethod,
      payment_status: result.payment_status || 'paid',
      is_suspicious: result.is_suspicious,
      review_status: result.is_suspicious ? 'pending_review' : 'cleared',
      tx_hash: result.blockchain?.tx_hash || '',
      donated_at: new Date().toISOString(),
    })
  }

  return (
    <div className="container page-pad">
      <div className="mb-16">
        <Link to="/campaigns" className="btn btn-outline btn-sm">← Back to Marketplace</Link>
      </div>

      <div className="detail-grid">
        <div className="flex-col gap-24">
          <GlassCard>
            <div className="flex-between gap-12 mb-16" style={{ flexWrap: 'wrap' }}>
              <div className="flex gap-8" style={{ flexWrap: 'wrap', alignItems: 'center' }}>
                <span className={`badge ${statusBadge.cls}`}>{statusBadge.text}</span>
                {(campaign.is_active === false || campaign.is_active === 0) && (
                  <span className="badge badge-neutral">Archived</span>
                )}
                {Boolean(campaign.anonymized_at || campaign.is_anonymized) && (
                  <span className="badge badge-neutral">Personal Data Anonymized</span>
                )}
                <span className="badge badge-cyan">ML & Sepolia Protected</span>
              </div>
              {campaign.is_active !== false && campaign.is_active !== 0 && (
                <CampaignDeleteButton
                  campaign={campaign}
                  user={user}
                  disabled={deleteController.busy}
                  onTrigger={deleteController.openModal}
                />
              )}
            </div>
            <h1 style={{ marginTop: 4 }}>{campaign.title}</h1>
            <p className="text-dim text-sm">
              by <strong style={{ color: 'var(--ink)' }}>{campaign.creator_name}</strong> · Created {new Date(campaign.created_at).toLocaleDateString()}
            </p>
            <div className="hero-impact-photo" style={{ marginTop: 16, marginBottom: 16 }}>
              <img src={getCampaignMedia(campaign).src} alt={getCampaignMedia(campaign).alt} />
            </div>
            <p style={{ marginTop: 6, lineHeight: 1.75, whiteSpace: 'pre-line', color: 'var(--text)' }}>
              {campaign.description}
            </p>
          </GlassCard>

          {campaign.transparency_plan && (
            (campaign.transparency_plan.allocations?.length > 0 || campaign.transparency_plan.milestones?.length > 0) && (
              <GlassCard
                title="Transparency Plan"
                subtitle="Itemized INR fund allocation & expected completion timeline"
              >
                {campaign.transparency_plan.allocations?.length > 0 && (
                  <div className="flex-col gap-8 mb-16">
                    <strong className="text-sm" style={{ color: 'var(--ink)' }}>Fund Allocation</strong>
                    {campaign.transparency_plan.allocations.map((a, idx) => (
                      <div key={a.id || idx} className="flex-between text-sm" style={{ borderBottom: '1px solid var(--line)', paddingBottom: 6 }}>
                        <span>{a.expense_name}</span>
                        <span className="mono" style={{ color: 'var(--cyan-2)' }}>{formatInr(a.amount)}</span>
                      </div>
                    ))}
                  </div>
                )}
                {campaign.transparency_plan.milestones?.length > 0 && (
                  <div className="flex-col gap-8">
                    <strong className="text-sm" style={{ color: 'var(--ink)' }}>Expected Milestone Timeline</strong>
                    {campaign.transparency_plan.milestones.map((m, idx) => (
                      <div key={m.id || idx} className="text-sm" style={{ borderLeft: '2px solid var(--cyan-2)', paddingLeft: 10 }}>
                        <span className="badge badge-cyan mono" style={{ marginRight: 8 }}>{m.target_date}</span>
                        <strong style={{ color: 'var(--ink)' }}>{m.title}</strong>
                        {m.description && <div className="text-dim" style={{ marginTop: 2 }}>{m.description}</div>}
                      </div>
                    ))}
                  </div>
                )}
              </GlassCard>
            )
          )}

          <GlassCard
            title={`Donation Verification Ledger (${donations.length})`}
            subtitle="Every verified donation is screened and anchored when blockchain is enabled"
          >
            {donations.length === 0 ? (
              <p className="text-faint text-sm" style={{ margin: 0 }}>
                No verified donations recorded yet — be the first supporter.
              </p>
            ) : (
              <>
                <div className="ledger-stack">
                  {visibleDonations.map((d) => (
                    <div className="ledger-block" key={d.id} style={{ flexWrap: 'wrap', gap: 12 }}>
                      <div className="ledger-block-left">
                        <div className={`ledger-icon ${d.is_suspicious ? 'pending' : ''}`}>
                          {d.is_suspicious ? '⚠' : '✓'}
                        </div>
                        <div>
                          <div className="ledger-title">
                            {d.donor_name}{' '}
                            {d.payment_method && (
                              <span className="badge badge-neutral" style={{ marginLeft: 6, fontSize: 10.5 }}>
                                {METHOD_SHORT_LABELS[d.payment_method] || String(d.payment_method).toUpperCase()}
                              </span>
                            )}
                          </div>
                          <div className="flex gap-8 mt-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
                            <HashChip
                              hash={d.tx_hash || ''}
                              href={d.tx_hash ? `${etherscanBase}${d.tx_hash}` : undefined}
                              status={d.is_suspicious ? 'pending' : 'verified'}
                            />
                            <span className="ledger-sub">{new Date(d.donated_at).toLocaleString()}</span>
                          </div>
                        </div>
                      </div>

                      <div className="flex gap-8" style={{ alignItems: 'center' }}>
                        <div className="ledger-amount">{formatDonationAmount(d, null)}</div>
                        <button
                          type="button"
                          className="btn btn-outline btn-sm"
                          onClick={() => setActiveReceipt({ ...d, campaign_id: campaign.id, campaign_title: campaign.title })}
                        >
                          Receipt
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
                <PaginationBar
                  page={ledgerPage}
                  pageSize={LEDGER_PAGE_SIZE}
                  totalItems={donations.length}
                  onPageChange={setLedgerPage}
                />
              </>
            )}
          </GlassCard>
        </div>

        <GlassCard className="sticky-donate" padded>
          <div style={{ position: 'sticky', top: 92 }}>
            <div className="stat-num mono" style={{ fontSize: 30, color: 'var(--cyan-2)' }}>
              {formatCampaignAmount(campaign, 'current')}
            </div>
            <div className="text-sm text-dim mb-16">
              raised of {formatCampaignAmount(campaign, 'goal')} goal
            </div>
            <div className="progress mb-16">
              <div className="progress-fill" style={{ width: `${progressPct}%` }} />
            </div>
            <div className="text-sm text-dim mb-24 mono">
              {campaign.progress}% funded · {campaign.donation_count ?? donations.length} donation{(campaign.donation_count ?? donations.length) === 1 ? '' : 's'}
            </div>

            {result && (
              <Alert type={result.is_suspicious ? 'warning' : 'success'}>
                <div>
                  {result.is_suspicious ? (
                    <>
                      <div>
                        Thank you — your {formatInr(result.amount, null)} donation was verified and queued for routine review (Risk: {result.risk_level || 'Medium'}).
                      </div>
                      {result.reason_codes?.length > 0 && (
                        <div className="text-sm mt-8">
                          Checks noted: {result.reason_codes.map((c) => USER_REASON_LABELS[c] || c).join(', ')}. No action is needed from you.
                        </div>
                      )}
                    </>
                  ) : (
                    `Thank you! ${formatInr(result.amount, null)} donation verified via ${(result.payment_method || paymentMethod).toUpperCase()}.`
                  )}
                  {result.blockchain?.success && result.blockchain?.tx_hash && safeHttpUrl(result.blockchain.etherscan_url) && (
                    <div className="mt-8 text-sm">
                      🔗 Confirmed on-chain:{' '}
                      <a href={safeHttpUrl(result.blockchain.etherscan_url)} target="_blank" rel="noopener noreferrer" style={{ textDecoration: 'underline', color: 'var(--cyan-2)' }}>
                        View on Etherscan ↗
                      </a>
                    </div>
                  )}
                  {result.blockchain && !result.blockchain.success && (
                    <div className="mt-8 text-sm">Saved to database. Blockchain record off-chain ({result.blockchain.error || 'not configured'}).</div>
                  )}
                  <div className="mt-8">
                    <button type="button" className="btn btn-outline btn-sm" onClick={openReceiptForLatest}>
                      View Printable Receipt
                    </button>
                  </div>
                </div>
              </Alert>
            )}
            {paymentNotice && <Alert type={paymentNotice.type}>{paymentNotice.text}</Alert>}
            {error && <Alert type="danger">{error}</Alert>}

            {campaign.is_funded ? (
              <div className="alert alert-info">This campaign has reached its goal. Donations are now closed, but the campaign stays visible for transparency.</div>
            ) : (campaign.is_active === false || campaign.is_active === 0) ? (
              <div className="alert alert-warning">This campaign has been archived and is not accepting donations. Existing transaction and blockchain records remain preserved for audit integrity.</div>
            ) : !canDonate ? (
              <div className="alert alert-warning">This campaign is currently {campaign.status !== 'approved' ? `(${campaign.status})` : 'inactive'} and not accepting donations yet.</div>
            ) : !user ? (
              <div>
                <p className="text-sm text-dim mb-16">Sign in to support this project with verified INR checkout.</p>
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
                  <label htmlFor="donation-amount">Donation Amount (₹)</label>
                  <input
                    id="donation-amount"
                    type="number"
                    min="1"
                    max="10000000"
                    step="0.01"
                    required
                    value={amount}
                    onChange={(e) => setAmount(e.target.value)}
                    placeholder="e.g. 500"
                  />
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
        </GlassCard>
      </div>

      <SandboxCheckoutModal
        order={sandboxOrder}
        onOutcome={handleSandboxOutcome}
        onCancel={() => sandboxOrder && handleCheckoutCancel(sandboxOrder.order_id)}
      />

      <DonationReceiptModal
        donation={activeReceipt}
        donorName={activeReceipt?.donor_name || user?.full_name || user?.username || 'Supporter'}
        etherscanBase={etherscanBase}
        onClose={() => setActiveReceipt(null)}
      />

      <CampaignDeleteModal
        target={deleteController.target}
        mode={deleteController.mode}
        busy={deleteController.busy}
        onConfirm={deleteController.confirm}
        onCancel={deleteController.closeModal}
      />
    </div>
  )
}
