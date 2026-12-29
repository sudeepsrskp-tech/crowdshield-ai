import type { Campaign } from '../types/api'

export interface CampaignVisualMedia {
  src: string
  alt: string
  category: string
}

const MEDIA_LIBRARY: CampaignVisualMedia[] = [
  {
    src: '/images/campaigns/education.jpg',
    alt: 'Students studying in a sunlit classroom supported by community donors',
    category: 'Education',
  },
  {
    src: '/images/campaigns/solar-clinic.jpg',
    alt: 'Solar-powered community clinic serving families cleanly',
    category: 'Healthcare & Energy',
  },
  {
    src: '/images/campaigns/environment-planting.jpg',
    alt: 'Local volunteers planting saplings for sustainable green restoration',
    category: 'Sustainability',
  },
  {
    src: '/images/campaigns/clean-water.jpg',
    alt: 'Clean drinking water station supporting rural community wellbeing',
    category: 'Clean Water',
  },
]

export function getCampaignMedia(campaign: Partial<Campaign> | null | undefined): CampaignVisualMedia {
  const title = String(campaign?.title || '').toLowerCase()
  const desc = String(campaign?.description || '').toLowerCase()
  const text = `${title} ${desc}`

  if (/educat|student|school|book|tuition|scholarship|learn/.test(text)) {
    return {
      src: '/images/campaigns/education.jpg',
      alt: campaign?.title ? `${campaign.title} — community education impact photograph` : MEDIA_LIBRARY[0].alt,
      category: 'Education',
    }
  }
  if (/health|clinic|medic|hospital|doctor|solar|energy|power|microgrid/.test(text)) {
    return {
      src: '/images/campaigns/solar-clinic.jpg',
      alt: campaign?.title ? `${campaign.title} — healthcare and clean energy impact photograph` : MEDIA_LIBRARY[1].alt,
      category: 'Healthcare & Solar',
    }
  }
  if (/plant|tree|forest|agri|farm|green|climate|seed/.test(text)) {
    return {
      src: '/images/campaigns/environment-planting.jpg',
      alt: campaign?.title ? `${campaign.title} — sustainable restoration photograph` : MEDIA_LIBRARY[2].alt,
      category: 'Sustainability',
    }
  }
  if (/water|well|sanit|hygiene|filter|drink/.test(text)) {
    return {
      src: '/images/campaigns/clean-water.jpg',
      alt: campaign?.title ? `${campaign.title} — clean water community photograph` : MEDIA_LIBRARY[3].alt,
      category: 'Clean Water',
    }
  }

  const idx = Math.abs(Number(campaign?.id || 0)) % MEDIA_LIBRARY.length
  const fallback = MEDIA_LIBRARY[idx] || MEDIA_LIBRARY[0]
  return {
    ...fallback,
    alt: campaign?.title ? `${campaign.title} — community impact photograph` : fallback.alt,
  }
}
