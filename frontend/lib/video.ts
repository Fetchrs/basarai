import type { VideoLength } from '@/types'

export const VIDEO_LENGTHS: VideoLength[] = [4, 8, 12]

// Keep in step with VIDEO_PRICE_PER_SECOND_USD in backend/app/services/presets.py.
const PRICE_PER_SECOND_USD = 0.0695

export function videoCostEstimateUsd(length: VideoLength): number {
  return length * PRICE_PER_SECOND_USD
}

export function costEstimateText(usd: number): string {
  return `≈ $${usd.toFixed(2)}`
}

export function elapsedText(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}
