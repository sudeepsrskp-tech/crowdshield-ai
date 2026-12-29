import { useCallback, useRef, useState } from 'react'
import { campaignHasFinancialHistory, deleteCampaign, extractApiError } from '../services/campaignService'
import type { Campaign, DeleteCampaignResponse } from '../types/api'

interface DeleteErrorShape {
  response?: {
    status?: number
    data?: {
      error?: string
      code?: string
      can_archive?: boolean
    }
  }
}

export interface UseCampaignDeleteOptions {
  onSuccess?: (campaign: Campaign, result: DeleteCampaignResponse, mode: 'delete' | 'archive') => void
  onError?: (message: string, campaign: Campaign) => void
}

/**
 * Shared stateful controller for Delete/Archive confirmation modal + duplicate-click prevention.
 */
export function useCampaignDelete(options: UseCampaignDeleteOptions = {}) {
  const [target, setTarget] = useState<Campaign | null>(null)
  const [mode, setMode] = useState<'delete' | 'archive'>('delete')
  const [busy, setBusy] = useState(false)
  const inFlightRef = useRef(false)

  const openModal = useCallback((campaign: Campaign, explicitMode?: 'delete' | 'archive') => {
    if (inFlightRef.current) return
    const nextMode = explicitMode || (campaignHasFinancialHistory(campaign) ? 'archive' : 'delete')
    setTarget(campaign)
    setMode(nextMode)
  }, [])

  const closeModal = useCallback(() => {
    if (inFlightRef.current) return
    setTarget(null)
  }, [])

  const confirm = useCallback(async () => {
    if (!target || inFlightRef.current) return
    const activeTarget = target
    const activeMode = mode
    inFlightRef.current = true
    setBusy(true)
    try {
      const res = await deleteCampaign(activeTarget.id, activeMode)
      const resolvedAction = res.action || (activeMode === 'archive' ? 'archived' : 'deleted')
      setTarget(null)
      options.onSuccess?.(activeTarget, { ...res, action: resolvedAction }, resolvedAction === 'archived' ? 'archive' : 'delete')
    } catch (err) {
      const typed = err as DeleteErrorShape
      if (activeMode === 'delete' && typed?.response?.status === 409 && typed?.response?.data?.can_archive) {
        // Backend detected financial/blockchain history added concurrently -> switch modal cleanly to archive mode.
        setMode('archive')
        options.onError?.(
          typed.response.data.error || 'This campaign has existing transactions and can only be archived.',
          activeTarget,
        )
        return
      }
      setTarget(null)
      options.onError?.(extractApiError(err, 'Could not delete campaign.'), activeTarget)
    } finally {
      inFlightRef.current = false
      setBusy(false)
    }
  }, [target, mode, options])

  return {
    target,
    mode,
    busy,
    openModal,
    closeModal,
    confirm,
  }
}
