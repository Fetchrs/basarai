import { describe, expect, it } from 'vitest'
import { errorLink } from './error-link'

describe('errorLink', () => {
  it('sends a rejected key to the Keys page', () => {
    expect(errorLink('INVALID_KEY', 'image', 'b1')).toEqual({
      href: '/b1/keys', label: 'Review your keys',
    })
  })

  it('sends a key without video access to AI Studio billing', () => {
    expect(errorLink('VIDEO_NOT_AVAILABLE', 'video', 'b1')).toEqual({
      href: 'https://aistudio.google.com/billing', label: 'Open AI Studio billing',
    })
  })

  it('sends a video stopped by a limit to AI Studio limits', () => {
    expect(errorLink('RATE_LIMITED', 'video', 'b1')).toEqual({
      href: 'https://aistudio.google.com/rate-limit', label: 'Open AI Studio limits',
    })
  })

  it('has no link for an image stopped by a limit, which may be at OpenAI', () => {
    expect(errorLink('RATE_LIMITED', 'image', 'b1')).toBeNull()
  })

  it('sends an empty OpenRouter account to where credits are added', () => {
    expect(errorLink('OUT_OF_CREDITS', 'image', 'b1')).toEqual({
      href: 'https://openrouter.ai/credits', label: 'Add credits',
    })
  })

  it('has no link when there is nowhere to go', () => {
    expect(errorLink('CONTENT_POLICY', 'video', 'b1')).toBeNull()
  })
})
