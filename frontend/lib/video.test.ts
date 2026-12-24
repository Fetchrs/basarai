import { describe, expect, it } from 'vitest'
import { costEstimateText, elapsedText, videoLengthLabel } from './video'

describe('costEstimateText', () => {
  it.each([
    [0.28, '≈ $0.28'],
    [0.5, '≈ $0.50'],
    [12, '≈ $12.00'],
  ])('shows %f dollars as %s', (usd, text) => {
    expect(costEstimateText(usd)).toBe(text)
  })
})

describe('videoLengthLabel', () => {
  it('shows a length with the Cost Estimate Basar gave for it', () => {
    expect(videoLengthLabel({ seconds: 8, cost_estimate_usd: 0.99 })).toBe('8s ≈ $0.99')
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
