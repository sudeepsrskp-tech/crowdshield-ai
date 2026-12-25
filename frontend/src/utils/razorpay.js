// Razorpay Checkout loader & helper (INR UPI, Cards, Netbanking, Wallets).
// Keeps all payment entry fields inside Razorpay's hosted checkout iframe so
// raw card numbers, CVVs, and UPI PINs never touch our DOM or backend APIs.

export const RAZORPAY_CHECKOUT_URL = 'https://checkout.razorpay.com/v1/checkout.js'

export const DEFAULT_PAYMENT_METHODS = [
  {
    id: 'upi',
    label: 'UPI (GPay, PhonePe, Paytm, BHIM)',
    description: 'Instant INR transfer via UPI ID or QR inside Razorpay Checkout',
    supports_inr: true,
  },
  {
    id: 'card',
    label: 'Credit / Debit Card',
    description: 'Visa, Mastercard, RuPay handled securely inside Razorpay hosted checkout',
    supports_inr: true,
  },
  {
    id: 'netbanking',
    label: 'Netbanking',
    description: 'Pay via major Indian banks over encrypted bank redirect',
    supports_inr: true,
  },
  {
    id: 'wallet',
    label: 'Digital Wallets',
    description: 'Pay via supported Indian wallets inside Razorpay Checkout',
    supports_inr: true,
  },
]

export function loadRazorpayScript() {
  if (typeof globalThis.Razorpay === 'function') {
    return Promise.resolve(globalThis.Razorpay)
  }
  if (typeof document === 'undefined' || !document.createElement || !document.head) {
    return Promise.reject(new Error('Razorpay Checkout requires a browser environment.'))
  }
  const existing = document.querySelector?.(`script[src="${RAZORPAY_CHECKOUT_URL}"]`)
  if (existing) {
    return new Promise((resolve, reject) => {
      existing.addEventListener('load', () => resolve(globalThis.Razorpay))
      existing.addEventListener('error', () => reject(new Error('Failed to load Razorpay Checkout SDK.')))
    })
  }
  return new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = RAZORPAY_CHECKOUT_URL
    script.async = true
    script.onload = () => {
      if (typeof globalThis.Razorpay === 'function') {
        resolve(globalThis.Razorpay)
      } else {
        reject(new Error('Razorpay Checkout SDK loaded without global Razorpay constructor.'))
      }
    }
    script.onerror = () => reject(new Error('Could not load Razorpay Checkout SDK. Check internet/CSP settings.'))
    document.head.appendChild(script)
  })
}

export function buildRazorpayDisplayConfig(method) {
  const chosen = String(method || 'upi').toLowerCase()
  const instrumentMap = {
    upi: { name: 'Pay with UPI', instruments: [{ method: 'upi' }] },
    card: { name: 'Pay with Card', instruments: [{ method: 'card' }] },
    netbanking: { name: 'Pay with Netbanking', instruments: [{ method: 'netbanking' }] },
    wallet: { name: 'Pay with Wallet', instruments: [{ method: 'wallet' }] },
  }
  const block = instrumentMap[chosen]
  if (!block) return undefined
  return {
    display: {
      blocks: { selected: block },
      sequence: ['block.selected'],
      preferences: { show_default_blocks: true },
    },
  }
}

export async function openRazorpayCheckout(orderData, { onSuccess, onCancel, onFailure } = {}) {
  const RazorpayCtor = await loadRazorpayScript()
  let settled = false

  const options = {
    key: orderData.key_id,
    amount: orderData.amount_paise,
    currency: orderData.currency || 'INR',
    name: 'CrowdFundPro',
    description: `Support "${orderData.campaign_title || 'Campaign'}"`,
    order_id: orderData.order_id,
    prefill: orderData.prefill || {},
    notes: {
      campaign_id: String(orderData.campaign_id || ''),
      payment_method: String(orderData.payment_method || 'upi'),
    },
    config: buildRazorpayDisplayConfig(orderData.payment_method),
    theme: { color: '#1b6f4a' },
    handler: async (response) => {
      settled = true
      await onSuccess?.(response)
    },
    modal: {
      ondismiss: async () => {
        if (!settled) {
          settled = true
          await onCancel?.()
        }
      },
    },
  }

  const rzp = new RazorpayCtor(options)
  if (typeof rzp.on === 'function') {
    rzp.on('payment.failed', async (failResp) => {
      settled = true
      await onFailure?.(failResp)
    })
  }
  rzp.open()
  return rzp
}
