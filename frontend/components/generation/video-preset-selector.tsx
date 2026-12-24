'use client'

import { Eyebrow } from '@/components/ui/eyebrow'
import { PLATFORM_PRESETS, VIDEO_PRESET_ROWS } from '@/lib/presets'
import { cn } from '@/lib/utils'
import type { VideoPreset } from '@/types'

interface VideoPresetSelectorProps {
  value: VideoPreset
  onChange: (value: VideoPreset) => void
  disabled?: boolean
}

export function VideoPresetSelector({ value, onChange, disabled }: VideoPresetSelectorProps) {
  return (
    <div className="flex flex-col gap-2">
      <Eyebrow>Platform</Eyebrow>
      <div role="radiogroup" aria-label="Platform" className="flex flex-col gap-3">
        {VIDEO_PRESET_ROWS.map((row) => (
          <div key={row.label} className="flex flex-col gap-1.5">
            <span className="text-[12px] text-muted-foreground">{row.label}</span>
            <div className="flex flex-wrap gap-2">
              {row.presets.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  role="radio"
                  aria-checked={preset === value}
                  disabled={disabled}
                  onClick={() => onChange(preset)}
                  className={cn(
                    'rounded-full border px-3 py-1 text-[13px] transition-colors duration-fast ease-out',
                    preset === value
                      ? 'border-brand bg-brand-weak text-brand'
                      : 'border-border bg-card hover:border-brand-border',
                    disabled && 'cursor-not-allowed opacity-50',
                  )}
                >
                  {PLATFORM_PRESETS[preset].label}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
