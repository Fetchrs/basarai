'use client'
// PROTOTYPE (throwaway): pick one of the Brand's real image Generations as a video's start image.

import { useGenerationHistory } from '@/hooks/use-generation-history'
import { cn } from '@/lib/utils'
import type { GenerationHistoryItem } from '@/types'

export function useBrandImages(brandId: string) {
  const { items, loading } = useGenerationHistory(brandId, undefined, 'succeeded')
  return { images: items.filter((i) => i.image_url), loading }
}

export function cropWarning(image: GenerationHistoryItem | undefined, vertical: boolean) {
  if (!image) return null
  const r = image.width / image.height
  const target = vertical ? 9 / 16 : 16 / 9
  if (Math.abs(r - target) < 0.05) return null
  return vertical
    ? 'This image isn’t 9:16, so its left and right edges will be cut.'
    : 'This image isn’t 16:9, so its top and bottom will be cut.'
}

export function StartImageStrip({
  images, value, onChange, disabled,
}: {
  images: GenerationHistoryItem[]
  value: string | null
  onChange: (id: string | null) => void
  disabled?: boolean
}) {
  return (
    <div className="flex gap-2 overflow-x-auto pb-1">
      <button
        type="button"
        disabled={disabled}
        onClick={() => onChange(null)}
        className={cn(
          'flex h-16 w-16 shrink-0 items-center justify-center rounded-md border text-[11px] text-muted-foreground',
          value === null ? 'border-brand ring-2 ring-brand/30' : 'border-border',
        )}
      >
        None
      </button>
      {images.map((img) => (
        <button
          key={img.id}
          type="button"
          disabled={disabled}
          onClick={() => onChange(img.id)}
          title={img.prompt_excerpt}
          className={cn(
            'h-16 w-16 shrink-0 overflow-hidden rounded-md border',
            value === img.id ? 'border-brand ring-2 ring-brand/30' : 'border-border',
          )}
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={img.image_url!} alt="" className="h-full w-full object-cover" />
        </button>
      ))}
    </div>
  )
}
