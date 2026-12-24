'use client'

import { Loader2 } from 'lucide-react'
import type { GenerationHistoryItem, GenerationKind } from '@/types'
import type { DeleteGenerationOutcome } from '@/hooks/use-delete-generation'
import { Button } from '@/components/ui/button'
import { HistoryTile } from './history-tile'

const NOTHING_YET: Record<GenerationKind | 'everything', string> = {
  everything: 'No Generations yet. Make your first image or video on Generate.',
  image: 'No images yet. Make your first one on Generate.',
  video: 'No videos yet. Make your first one on Generate.',
}

interface HistoryListProps {
  items: GenerationHistoryItem[]
  loading: boolean
  loadingMore: boolean
  error: string | null
  hasNext: boolean
  onLoadMore: () => void
  brandId: string
  search: string
  kind: GenerationKind | undefined
  /** Whether a filter other than the kind is set. */
  filtered: boolean
  onDelete: (item: GenerationHistoryItem) => Promise<DeleteGenerationOutcome>
}

export function HistoryList({
  items,
  loading,
  loadingMore,
  error,
  hasNext,
  onLoadMore,
  brandId,
  search,
  kind,
  filtered,
  onDelete,
}: HistoryListProps) {
  if (loading) {
    return (
      <div className="flex items-center justify-center py-20">
        <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
      </div>
    )
  }

  if (error) {
    return (
      <div className="rounded-md border border-destructive/30 bg-[color-mix(in_srgb,hsl(var(--destructive))_8%,white)] p-4 text-center">
        <p className="text-[13px] text-destructive">{error}</p>
      </div>
    )
  }

  const loadMore = hasNext ? (
    <div className="flex justify-center">
      <Button
        type="button"
        variant="outline"
        onClick={onLoadMore}
        disabled={loadingMore}
      >
        {loadingMore ? 'Loading…' : 'Load more'}
      </Button>
    </div>
  ) : null

  if (items.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center gap-6 py-20 text-center">
        <p className="text-muted-foreground">
          {filtered ? 'No Generations match these filters.' : NOTHING_YET[kind ?? 'everything']}
        </p>
        {loadMore}
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-start gap-2">
        {items.map((item) => (
          <HistoryTile key={item.id} item={item} brandId={brandId} search={search} onDelete={onDelete} />
        ))}
      </div>
      {loadMore}
    </div>
  )
}
