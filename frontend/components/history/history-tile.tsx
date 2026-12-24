'use client'

import { useState } from 'react'
import Link from 'next/link'
import { Clapperboard, ImageIcon, Loader2, TriangleAlert } from 'lucide-react'
import type { GenerationHistoryItem } from '@/types'
import type { DeleteGenerationOutcome } from '@/hooks/use-delete-generation'
import { lengthAndCostText } from '@/lib/history'
import { PLATFORM_PRESETS } from '@/lib/presets'
import { isGenerationFinal } from '@/lib/generation-poll'
import { DeleteGenerationDialog } from './delete-generation-dialog'
import { GalleryVideo } from './gallery-video'

const ROW_HEIGHT_PX = 240

interface HistoryTileProps {
  item: GenerationHistoryItem
  brandId: string
  search: string
  onDelete: (item: GenerationHistoryItem) => Promise<DeleteGenerationOutcome>
}

export function HistoryTile({ item, brandId, search, onDelete }: HistoryTileProps) {
  const presetLabel = PLATFORM_PRESETS[item.platform_preset]?.label ?? item.platform_preset
  const KindIcon = item.kind === 'video' ? Clapperboard : ImageIcon
  const lengthAndCost = lengthAndCostText(item)
  const [dialogOpen, setDialogOpen] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  async function handleConfirmDelete() {
    setDeleting(true)
    setDeleteError(null)
    try {
      const outcome = await onDelete(item)
      if (!outcome.ok) {
        setDeleteError(outcome.message ?? 'Failed to delete. Please try again.')
      } else {
        setDialogOpen(false)
      }
    } catch (err) {
      setDeleteError(err instanceof Error ? err.message : 'Failed to delete. Please try again.')
    } finally {
      setDeleting(false)
    }
  }

  return (
    <>
      <div
        className="group relative max-w-full overflow-hidden rounded-md bg-surface-sunken"
        // One row height, unless the screen is too narrow for the shape: then the whole tile shrinks.
        style={{
          width: Math.round((ROW_HEIGHT_PX * item.width) / item.height),
          aspectRatio: `${item.width} / ${item.height}`,
        }}
      >
        <Link
          href={`/${brandId}/history/${item.id}${search}`}
          aria-label={`${item.kind === 'video' ? 'Video' : 'Image'} for ${presetLabel}: ${item.prompt_excerpt}`}
          className="block h-full rounded-md no-underline focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand"
        >
          <TileMedia item={item} />
          <span className="absolute left-2 top-2 flex max-w-[calc(100%-16px)] items-center gap-1 rounded bg-white/85 px-1.5 py-0.5 text-[11px] text-slate-800">
            <KindIcon className="h-3 w-3 shrink-0" aria-hidden />
            <span className="truncate">{presetLabel}</span>
          </span>
        </Link>
        {/* A screen that can't hover always shows the strip. */}
        <div className="pointer-events-none absolute inset-x-0 bottom-0 bg-slate-950/75 p-2 text-[11px] leading-snug text-white opacity-0 transition-opacity duration-fast group-focus-within:opacity-100 group-hover:opacity-100 [@media(hover:none)]:opacity-100">
          <p className="line-clamp-2 break-words">{item.prompt_excerpt}</p>
          <div className="mt-1 flex flex-wrap gap-x-2 text-white/80">
            <span>{new Date(item.created_at).toLocaleDateString()}</span>
            <span className="capitalize">{item.status}</span>
            {lengthAndCost && <span>{lengthAndCost}</span>}
            <button
              type="button"
              onClick={() => setDialogOpen(true)}
              className="pointer-events-auto ml-auto rounded font-medium text-white underline underline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-white"
            >
              Delete
            </button>
          </div>
        </div>
      </div>
      <DeleteGenerationDialog
        open={dialogOpen}
        onOpenChange={setDialogOpen}
        onConfirm={handleConfirmDelete}
        loading={deleting}
        error={deleteError}
      />
    </>
  )
}

function TileMedia({ item }: { item: GenerationHistoryItem }) {
  const [imageUnavailable, setImageUnavailable] = useState(false)

  if (item.video_url) return <GalleryVideo src={item.video_url} poster={item.poster_url} />
  if (item.image_url && !imageUnavailable) {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={item.image_url}
        alt=""
        className="h-full w-full object-cover"
        onError={() => setImageUnavailable(true)}
      />
    )
  }

  const running = !isGenerationFinal(item.status)
  const Icon = running ? Loader2 : TriangleAlert
  return (
    <div className="flex h-full flex-col items-center justify-center gap-2 p-3 text-center text-[12px] text-muted-foreground [@media(hover:none)]:pb-20">
      <Icon className={running ? 'h-5 w-5 animate-spin' : 'h-5 w-5'} aria-hidden />
      {running && item.kind === 'video' && <span>Making video… usually under a minute</span>}
      {running && item.kind === 'image' && 'In progress'}
      {item.status === 'failed' && 'Failed'}
      {item.status === 'succeeded' && 'Image unavailable'}
    </div>
  )
}
