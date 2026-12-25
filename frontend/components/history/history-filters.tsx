'use client'

import { SegmentedControl } from '@/components/ui/segmented-control'
import { PRESET_FILTER_GROUPS } from '@/lib/presets'
import { PROVIDER_OPTIONS } from '@/lib/providers'
import type { GenerationStatus } from '@/types'

const STATUS_OPTIONS: { value: GenerationStatus; label: string }[] = [
  { value: 'pending', label: 'Pending' },
  { value: 'processing', label: 'Processing' },
  { value: 'succeeded', label: 'Succeeded' },
  { value: 'failed', label: 'Failed' },
]

interface HistoryFiltersProps {
  provider: string | undefined
  status: string | undefined
  preset: string | undefined
  onProviderChange: (value: string | undefined) => void
  onStatusChange: (value: string | undefined) => void
  onPresetChange: (value: string | undefined) => void
}

export function HistoryFilters({
  provider,
  status,
  preset,
  onProviderChange,
  onStatusChange,
  onPresetChange,
}: HistoryFiltersProps) {
  const statusValue = STATUS_OPTIONS.some((o) => o.value === status) ? (status as GenerationStatus) : 'all'

  return (
    <div className="flex flex-wrap items-center gap-3">
      <SegmentedControl
        aria-label="Status"
        value={statusValue}
        onChange={(v) => onStatusChange(v === 'all' ? undefined : v)}
        options={[{ value: 'all', label: 'All' }, ...STATUS_OPTIONS]}
      />
      <label htmlFor="history-provider" className="sr-only">
        Filter by provider
      </label>
      <select
        id="history-provider"
        value={provider ?? ''}
        onChange={(e) => onProviderChange(e.target.value || undefined)}
        className="h-10 rounded-md border border-input bg-background px-3 text-[13px] shadow-xs focus-visible:border-brand focus-visible:shadow-[0_0_0_3px_var(--brand-ring)] focus-visible:outline-none"
      >
        <option value="">All providers</option>
        {PROVIDER_OPTIONS.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
      <label htmlFor="history-preset" className="sr-only">
        Filter by preset
      </label>
      <select
        id="history-preset"
        value={preset ?? ''}
        onChange={(e) => onPresetChange(e.target.value || undefined)}
        className="h-10 rounded-md border border-input bg-background px-3 text-[13px] shadow-xs focus-visible:border-brand focus-visible:shadow-[0_0_0_3px_var(--brand-ring)] focus-visible:outline-none"
      >
        <option value="">All presets</option>
        {PRESET_FILTER_GROUPS.map((group) => (
          <optgroup key={group.label} label={group.label}>
            {group.options.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </optgroup>
        ))}
      </select>
    </div>
  )
}
