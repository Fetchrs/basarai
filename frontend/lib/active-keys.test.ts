import { describe, expect, it } from 'vitest'
import { activeKeysOf } from './active-keys'
import type { ProviderKey } from '@/types'

function key(overrides: Partial<ProviderKey>): ProviderKey {
  return {
    id: 'k1',
    provider: 'gemini',
    label: null,
    key_hint: null,
    is_active: true,
    is_valid: true,
    last_validated_at: null,
    last_validation_error: null,
    no_video_access_at: null,
    created_at: '2026-12-24T00:00:00Z',
    ...overrides,
  }
}

const FLAGGED = '2026-12-24T10:00:00Z'

describe('activeKeysOf', () => {
  it('has nothing without keys', () => {
    expect(activeKeysOf([])).toEqual({
      openaiActive: false, geminiActive: false, geminiKeyWithoutVideo: null,
    })
  })

  it('ignores inactive keys, flagged or not', () => {
    expect(activeKeysOf([key({ is_active: false, no_video_access_at: FLAGGED })])).toEqual({
      openaiActive: false, geminiActive: false, geminiKeyWithoutVideo: null,
    })
  })

  it('names the active Gemini key that is flagged', () => {
    const keys = [key({ id: 'old', is_active: false }), key({ id: 'new', no_video_access_at: FLAGGED })]
    expect(activeKeysOf(keys)).toEqual({
      openaiActive: false, geminiActive: true, geminiKeyWithoutVideo: 'new',
    })
  })

  it('has both Providers when both keys are active', () => {
    expect(activeKeysOf([key({}), key({ id: 'k2', provider: 'openai' })])).toEqual({
      openaiActive: true, geminiActive: true, geminiKeyWithoutVideo: null,
    })
  })
})
