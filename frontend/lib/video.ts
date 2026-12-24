import type { VideoLengthChoice } from '@/types'

export function costEstimateText(usd: number): string {
  return `≈ $${usd.toFixed(2)}`
}

/** A length as the form offers it, next to what it costs. */
export function videoLengthLabel({ seconds, cost_estimate_usd }: VideoLengthChoice): string {
  return `${seconds}s ${costEstimateText(cost_estimate_usd)}`
}

export function elapsedText(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}
