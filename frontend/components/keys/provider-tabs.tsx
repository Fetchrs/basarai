'use client'

import type { ReactNode } from 'react'
import { PROVIDER_OPTIONS } from '@/lib/providers'
import type { Provider, ProviderKey } from '@/types'
import { SegmentedControl } from '@/components/ui/segmented-control'

interface ProviderTabsProps {
  keys: ProviderKey[]
  value: Provider
  onChange: (provider: Provider) => void
  children: (filteredKeys: ProviderKey[]) => ReactNode
}

export function ProviderTabs({ keys, value, onChange, children }: ProviderTabsProps) {
  const filteredKeys = keys.filter((k) => k.provider === value)

  return (
    <div className="space-y-4">
      <SegmentedControl
        aria-label="Provider"
        value={value}
        onChange={onChange}
        options={PROVIDER_OPTIONS.map((option) => ({
          value: option.value,
          label: `${option.label} (${keys.filter((k) => k.provider === option.value).length})`,
        }))}
      />
      {children(filteredKeys)}
    </div>
  )
}
