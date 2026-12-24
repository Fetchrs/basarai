import { describe, expect, it } from 'vitest'
import { historySearch, kindFilter, lengthAndCostText } from './history'

describe('historySearch', () => {
  it('keeps only the filters that are set', () => {
    expect(historySearch({})).toBe('')
    expect(historySearch({ kind: 'video', preset: 'x_video', status: undefined }, 'abc=')).toBe(
      '?preset=x_video&kind=video&cursor=abc%3D',
    )
  })
})

describe('kindFilter', () => {
  it.each([
    ['image', 'image'],
    ['video', 'video'],
    [null, undefined],
    ['gif', undefined],
  ])('reads %s from the address as %s', (param, kind) => {
    expect(kindFilter(param)).toBe(kind)
  })
})

describe('lengthAndCostText', () => {
  it("is a video's length and Cost Estimate", () => {
    expect(lengthAndCostText({ length_seconds: 8, cost_estimate_usd: 0.56 })).toBe('8s · ≈ $0.56')
  })

  it('is null for an image', () => {
    expect(lengthAndCostText({ length_seconds: null, cost_estimate_usd: null })).toBeNull()
  })
})
