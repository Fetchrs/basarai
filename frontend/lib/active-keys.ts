import type { ProviderKey } from '@/types'

export interface ActiveKeys {
  openaiActive: boolean
  geminiActive: boolean
  /** The active Gemini key's id when Basar learnt that it can't make videos. */
  geminiKeyIdWithoutVideo: string | null
}

export function activeKeysOf(keys: ProviderKey[]): ActiveKeys {
  const active = keys.filter((key) => key.is_active)
  const gemini = active.find((key) => key.provider === 'gemini')
  return {
    openaiActive: active.some((key) => key.provider === 'openai'),
    geminiActive: gemini !== undefined,
    geminiKeyIdWithoutVideo: gemini?.no_video_access_at ? gemini.id : null,
  }
}

/** What keeps a Brand from making videos. */
export type VideoBlock = 'keys_not_loaded' | 'no_key' | 'no_video_access'

/** Why this Brand can't make videos now, or null when it can or the keys aren't known yet. */
export function videoBlock({
  activeKeys,
  loading,
  error,
}: {
  activeKeys: ActiveKeys
  loading: boolean
  error: string | null
}): VideoBlock | null {
  if (error) return 'keys_not_loaded'
  if (loading) return null
  if (!activeKeys.geminiActive) return 'no_key'
  return activeKeys.geminiKeyIdWithoutVideo ? 'no_video_access' : null
}
