import type { GenerationKind } from '@/types'

export interface ErrorLink {
  href: string
  label: string
}

/** Where a User can fix what made a Generation fail, or null when it isn't a page. */
export function errorLink(code: string, kind: GenerationKind, brandId: string): ErrorLink | null {
  if (code === 'INVALID_KEY') {
    return { href: `/${brandId}/keys`, label: 'Review your keys' }
  }
  if (code === 'OUT_OF_CREDITS') {
    return { href: 'https://openrouter.ai/credits', label: 'Add credits' }
  }
  if (code === 'VIDEO_NOT_AVAILABLE') {
    return { href: 'https://aistudio.google.com/billing', label: 'Open AI Studio billing' }
  }
  // Images can come from another Provider, and their message doesn't mention AI Studio.
  if (code === 'RATE_LIMITED' && kind === 'video') {
    return { href: 'https://aistudio.google.com/rate-limit', label: 'Open AI Studio limits' }
  }
  return null
}
