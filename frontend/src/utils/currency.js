// Indian Rupee (INR) formatting and explicit historical USD -> INR conversion.

export const DEFAULT_CURRENCY = 'INR'
export const PAYMENT_CURRENCY = 'INR'
export const USD_TO_INR_RATE = 85

export function formatIndianNumber(value, decimals = null) {
  const num = Number(value || 0)
  if (!Number.isFinite(num)) return '0'
  const hasFraction = Math.abs(num % 1) > 1e-6
  const opts = decimals === null
    ? (hasFraction ? { minimumFractionDigits: 2, maximumFractionDigits: 2 } : { maximumFractionDigits: 0 })
    : { minimumFractionDigits: decimals, maximumFractionDigits: decimals }
  return new Intl.NumberFormat('en-IN', opts).format(num)
}

export function formatInr(value, decimals = null) {
  const num = Number(value || 0)
  if (!Number.isFinite(num)) return '₹0'
  const sign = num < 0 ? '-' : ''
  return `${sign}₹${formatIndianNumber(Math.abs(num), decimals)}`
}

export function toInr(value, currency = DEFAULT_CURRENCY, rate = USD_TO_INR_RATE) {
  const num = Number(value || 0)
  if (!Number.isFinite(num)) return 0
  if (String(currency || DEFAULT_CURRENCY).toUpperCase() === 'USD') {
    return Math.round(num * Number(rate || USD_TO_INR_RATE) * 100) / 100
  }
  return num
}

function _formatUsdOriginal(rawVal, decimals = null) {
  const num = Number(rawVal || 0)
  const hasFraction = Math.abs(num % 1) > 1e-6
  const opts = decimals === null
    ? (hasFraction ? { minimumFractionDigits: 2, maximumFractionDigits: 2 } : { maximumFractionDigits: 0 })
    : { minimumFractionDigits: decimals, maximumFractionDigits: decimals }
  return new Intl.NumberFormat('en-US', opts).format(num)
}

export function formatCampaignAmount(campaign, field = 'current', decimals = null) {
  const cur = String(campaign?.currency || DEFAULT_CURRENCY).toUpperCase()
  const rawVal = field === 'goal' ? campaign?.goal_amount : campaign?.current_amount
  const precomputedInr = field === 'goal' ? campaign?.goal_amount_inr : campaign?.current_amount_inr
  const inrVal = precomputedInr !== undefined && precomputedInr !== null
    ? Number(precomputedInr)
    : toInr(rawVal, cur, campaign?.exchange_rate)
  const primary = formatInr(inrVal, decimals)
  if (cur === 'USD') {
    return `${primary} ($${_formatUsdOriginal(rawVal, decimals)} USD)`
  }
  return primary
}

export function formatDonationAmount(donation, decimals = 2) {
  const cur = String(donation?.currency || DEFAULT_CURRENCY).toUpperCase()
  const rawVal = donation?.amount
  const precomputedInr = donation?.amount_inr
  const inrVal = precomputedInr !== undefined && precomputedInr !== null
    ? Number(precomputedInr)
    : toInr(rawVal, cur, donation?.exchange_rate)
  const primary = formatInr(inrVal, decimals)
  if (cur === 'USD') {
    return `${primary} ($${_formatUsdOriginal(rawVal, decimals)} USD)`
  }
  return primary
}
