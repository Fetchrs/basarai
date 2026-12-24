import { describe, expect, it } from 'vitest'
import { costEstimateText, elapsedText, videoCostEstimateUsd, videoLengthLabel } from './video'
import type { VideoLength } from '@/types'

describe('Cost Estimate text', () => {
  it.each<[VideoLength, string]>([
    [4, '≈ $0.28'],
    [8, '≈ $0.56'],
    [12, '≈ $0.83'],
  ])('of a %i second video is %s', (length, text) => {
    expect(costEstimateText(videoCostEstimateUsd(length))).toBe(text)
  })
})

describe('videoLengthLabel', () => {
  it.each<[VideoLength, string]>([
    [4, '4s ≈ $0.28'],
    [8, '8s ≈ $0.56'],
    [12, '12s ≈ $0.83'],
  ])('shows a %i second video with its Cost Estimate', (length, label) => {
    expect(videoLengthLabel(length)).toBe(label)
  })
})

describe('elapsedText', () => {
  it.each([
    [0, '0:00'],
    [12, '0:12'],
    [75, '1:15'],
  ])('shows %i seconds as %s', (seconds, text) => {
    expect(elapsedText(seconds)).toBe(text)
  })
})
