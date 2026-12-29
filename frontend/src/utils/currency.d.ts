export declare const DEFAULT_CURRENCY: 'INR'
export declare const PAYMENT_CURRENCY: 'INR'
export declare const USD_TO_INR_RATE: number

export declare function formatIndianNumber(value: number | string | null | undefined, decimals?: number | null): string
export declare function formatInr(value: number | string | null | undefined, decimals?: number | null): string
export declare function toInr(value: number | string | null | undefined, currency?: string, rate?: number): number
export declare function formatCampaignAmount(
  campaign: Record<string, unknown> | null | undefined,
  field?: 'current' | 'goal',
  decimals?: number | null,
): string
export declare function formatDonationAmount(
  donation: {
    amount?: number | string
    amount_inr?: number | string | null
    currency?: string
    exchange_rate?: number
  } | null | undefined,
  decimals?: number | null,
): string
