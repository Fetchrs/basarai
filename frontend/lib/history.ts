import type { GenerationHistoryItem, GenerationKind } from '@/types'
import { costEstimateText } from './video'

export interface HistoryFilters {
  provider?: string
  status?: string
  preset?: string
  kind?: GenerationKind
}

/** The query of a History address with these filters, reopened as far as `cursor`. */
export function historySearch(
  { provider, status, preset, kind }: HistoryFilters,
  cursor?: string | null,
): string {
  const params = new URLSearchParams()
  for (const [name, value] of Object.entries({ provider, status, preset, kind, cursor })) {
    if (value) params.set(name, value)
  }
  return params.size > 0 ? `?${params}` : ''
}

/** The kind an address asks for; anything else shows everything. */
export function kindFilter(param: string | null): GenerationKind | undefined {
  return param === 'image' || param === 'video' ? param : undefined
}

/** A video's length and Cost Estimate, or null for an image. */
export function lengthAndCostText({
  length_seconds,
  cost_estimate_usd,
}: Pick<GenerationHistoryItem, 'length_seconds' | 'cost_estimate_usd'>): string | null {
  if (length_seconds === null || cost_estimate_usd === null) return null
  return `${length_seconds}s · ${costEstimateText(cost_estimate_usd)}`
}
