import type { Provider } from '@/types'

export const PROVIDER_LABELS: Record<Provider, string> = {
  openai: 'OpenAI',
  gemini: 'Gemini',
  openrouter: 'OpenRouter',
}

export const PROVIDERS = Object.keys(PROVIDER_LABELS) as Provider[]

export const PROVIDER_OPTIONS = PROVIDERS.map((value) => ({ value, label: PROVIDER_LABELS[value] }))
