import type { ProviderKey } from '@/types'

export interface ActiveKeys {
  openaiActive: boolean
  geminiActive: boolean
  /** The active Gemini key's id when Basar learnt that it can't make videos. */
  geminiKeyWithoutVideo: string | null
}

export function activeKeysOf(keys: ProviderKey[]): ActiveKeys {
  const active = keys.filter((key) => key.is_active)
  const gemini = active.find((key) => key.provider === 'gemini')
  return {
    openaiActive: active.some((key) => key.provider === 'openai'),
    geminiActive: gemini !== undefined,
    geminiKeyWithoutVideo: gemini?.no_video_access_at ? gemini.id : null,
  }
}
