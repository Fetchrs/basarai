'use client'

import { useState } from 'react'
import { Loader2 } from 'lucide-react'
import { Eyebrow } from '@/components/ui/eyebrow'
import { useGenerationHistory } from '@/hooks/use-generation-history'
import type { StartImage } from '@/lib/start-image'
import { cn } from '@/lib/utils'

interface StartImageStripProps {
  brandId: string
  value: StartImage | null
  onChange: (image: StartImage | null) => void
  /** What the chosen image loses in the video's shape. */
  warning: string | null
  disabled?: boolean
}

export function StartImageStrip({ brandId, value, onChange, warning, disabled }: StartImageStripProps) {
  const { items, loading, loadingMore, error, hasNext, loadMore, refetch } = useGenerationHistory(
    brandId,
    { kind: 'image', status: 'succeeded' },
  )
  // The image chosen when the strip opened can be older than the first page.
  const [chosenAtFirst] = useState(value)
  const images: StartImage[] =
    chosenAtFirst && !items.some((item) => item.id === chosenAtFirst.id)
      ? [chosenAtFirst, ...items]
      : items
  const isEmpty = !loading && !error && images.length === 0

  return (
    <div className="flex flex-col gap-2">
      <Eyebrow>Start from an image (optional)</Eyebrow>
      {isEmpty ? (
        <p className="text-[12px] text-muted-foreground">
          This Brand has no images yet. Make one first to start a video from it.
        </p>
      ) : (
        <div
          role="radiogroup"
          aria-label="Start from an image"
          // The padding leaves room for the chosen tile's ring, which scrolling would clip.
          className="-m-1 flex gap-2 overflow-x-auto p-1 pb-2"
        >
          <Tile label="None" chosen={value === null} onChoose={() => onChange(null)} disabled={disabled}>
            None
          </Tile>
          {images.map((image) => (
            <Tile
              key={image.id}
              label={image.prompt_excerpt}
              chosen={value?.id === image.id}
              onChoose={() => onChange(image)}
              disabled={disabled}
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={image.image_url ?? undefined} alt="" loading="lazy" className="h-full w-full object-cover" />
            </Tile>
          ))}
          {loading && (
            <span className="flex h-16 w-16 shrink-0 items-center justify-center text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" aria-label="Loading images" />
            </span>
          )}
          {!loading && hasNext && (
            <button
              type="button"
              disabled={disabled || loadingMore}
              onClick={loadMore}
              className={cn(
                'h-16 w-16 shrink-0 rounded-md text-[11px] text-brand hover:underline',
                (disabled || loadingMore) && 'cursor-not-allowed opacity-50',
              )}
            >
              {loadingMore ? 'Loading…' : 'Load older'}
            </button>
          )}
        </div>
      )}
      {error && (
        <p className="text-[12px] text-destructive">
          Couldn&apos;t load your images.{' '}
          <button type="button" onClick={refetch} className="font-medium underline underline-offset-2">
            Try again
          </button>
        </p>
      )}
      {warning && (
        <p role="status" className="text-[12px] text-warning">
          {warning}
        </p>
      )}
    </div>
  )
}

interface TileProps {
  label: string
  chosen: boolean
  onChoose: () => void
  disabled?: boolean
  children: React.ReactNode
}

function Tile({ label, chosen, onChoose, disabled, children }: TileProps) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={chosen}
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={onChoose}
      className={cn(
        'flex h-16 w-16 shrink-0 items-center justify-center overflow-hidden rounded-md border bg-card text-[11px] text-muted-foreground transition-colors duration-fast ease-out',
        chosen ? 'border-brand ring-2 ring-[var(--brand-ring)]' : 'border-border hover:border-brand-border',
        disabled && 'cursor-not-allowed opacity-50',
      )}
    >
      {children}
    </button>
  )
}
