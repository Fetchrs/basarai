'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { ArrowLeft, Clapperboard, ImageIcon, Loader2 } from 'lucide-react'
import { PLATFORM_PRESETS } from '@/lib/presets'
import { PROVIDER_LABELS } from '@/lib/providers'
import { makeVideoHref } from '@/lib/start-image'
import { costEstimateText } from '@/lib/video'
import type { GenerationDetail } from '@/types'
import type { DeleteGenerationOutcome } from '@/hooks/use-delete-generation'
import { DownloadButton } from '@/components/generation/download-button'
import { ErrorMessage, UnreachableNotice } from '@/components/generation/error-message'
import { DeleteGenerationDialog } from './delete-generation-dialog'
import { StartImageLine } from './start-image-line'
import { isGenerationFinal, STATUS_BADGE_VARIANT } from '@/lib/generation-poll'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Notice } from '@/components/ui/notice'

interface HistoryDetailProps {
  detail: GenerationDetail
  brandId: string
  backSearch?: string
  /** Whether Basar doesn't answer about this running Generation now. */
  unreachable: boolean
  onDelete: () => Promise<DeleteGenerationOutcome>
  onDeleted: () => void
}

export function HistoryDetail({
  detail, brandId, backSearch, unreachable, onDelete, onDeleted,
}: HistoryDetailProps) {
  const preset = PLATFORM_PRESETS[detail.platform_preset]
  const backHref = `/${brandId}/history${backSearch ? `?${backSearch}` : ''}`
  const isVideo = detail.kind === 'video'
  const running = !isGenerationFinal(detail.status)
  const KindIcon = isVideo ? Clapperboard : ImageIcon
  const [dialogOpen, setDialogOpen] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)
  const [imageUnavailable, setImageUnavailable] = useState(false)
  const showImage = Boolean(detail.image_url) && !imageUnavailable
  const shouldShowUnavailable = detail.status === 'succeeded' && !showImage && !detail.video_url

  useEffect(() => {
    setImageUnavailable(false)
  }, [detail.id, detail.image_url])

  async function handleConfirmDelete() {
    setDeleting(true)
    setDeleteError(null)
    const outcome = await onDelete()
    setDeleting(false)
    if (outcome.ok) {
      onDeleted()
    } else {
      setDeleteError(outcome.message ?? 'Failed to delete. Please try again.')
    }
  }

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-6">
      <Link
        href={backHref}
        className="inline-flex items-center gap-1 text-[13px] text-muted-foreground no-underline hover:text-brand"
      >
        <ArrowLeft className="h-3.5 w-3.5" />
        Back to History
      </Link>

      {showImage && (
        <div className="overflow-hidden rounded-xl border border-[rgba(15,23,42,.10)] shadow-art">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={detail.image_url ?? undefined}
            alt={detail.prompt}
            className="w-full"
            onError={() => setImageUnavailable(true)}
          />
        </div>
      )}

      {detail.video_url && (
        <div className="flex justify-center overflow-hidden rounded-xl bg-slate-950 shadow-art">
          <video
            src={detail.video_url}
            poster={detail.poster_url ?? undefined}
            width={detail.width}
            height={detail.height}
            aria-label={detail.prompt}
            className={detail.height > detail.width ? 'max-h-[620px] w-auto' : 'w-full'}
            controls
            playsInline
          />
        </div>
      )}

      {running && (
        <div className="flex min-h-64 flex-col items-center justify-center gap-2 rounded-lg border border-dashed bg-surface-sunken p-6 text-center text-[13px] text-muted-foreground">
          <Loader2 className="h-5 w-5 animate-spin" aria-hidden />
          {isVideo
            ? 'This video is still being made. Usually under a minute, sometimes a few. This page updates when it finishes.'
            : 'This Generation is still being made. This page updates when it finishes.'}
        </div>
      )}

      {running && unreachable && <UnreachableNotice kind={detail.kind} />}

      {shouldShowUnavailable && (
        <div className="flex min-h-64 items-center justify-center rounded-lg border border-dashed bg-surface-sunken p-6 text-center text-[13px] text-muted-foreground">
          Image unavailable. The saved metadata is still here, but the stored image could not be loaded.
        </div>
      )}

      <div className="flex flex-col gap-4">
        <div>
          <h3 className="text-[13px] font-medium text-muted-foreground">Prompt</h3>
          <p className="mt-1 break-words text-[14px]">{detail.prompt}</p>
        </div>

        <div className="flex flex-wrap gap-2">
          <Badge variant="muted" className="gap-1 normal-case tracking-normal">
            <KindIcon className="h-3 w-3" aria-hidden />
            {isVideo ? 'Video' : 'Image'}
          </Badge>
          <Badge variant="muted" className="normal-case tracking-normal">{PROVIDER_LABELS[detail.provider]}</Badge>
          <Badge variant="muted" className="normal-case tracking-normal">{preset?.label ?? detail.platform_preset}</Badge>
          <Badge
            variant={STATUS_BADGE_VARIANT[detail.status]}
            className="normal-case tracking-normal"
          >
            {detail.status}
          </Badge>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Meta label="Model" value={detail.model} />
          <Meta label="Size" value={`${detail.width} × ${detail.height}`} mono />
          {detail.length_seconds !== null && (
            <Meta label="Length" value={`${detail.length_seconds} seconds`} />
          )}
          {detail.cost_estimate_usd !== null && (
            <Meta
              label="Cost Estimate"
              value={`${costEstimateText(detail.cost_estimate_usd)} on your Gemini bill`}
            />
          )}
          <Meta label="Logo Mode" value={detail.logo_mode.replace('_', ' ')} />
          <Meta label="Created" value={new Date(detail.created_at).toLocaleString()} />
          {detail.completed_at && (
            <Meta label="Completed" value={new Date(detail.completed_at).toLocaleString()} />
          )}
        </div>

        {isVideo && (
          <StartImageLine
            brandId={brandId}
            startImageId={detail.start_image_generation_id}
            backSearch={backSearch}
          />
        )}

        {detail.warnings.map((warning) => (
          <Notice key={warning} variant="warning">{warning}</Notice>
        ))}

        {detail.status === 'failed' && detail.error_code && (
          <ErrorMessage
            code={detail.error_code}
            message={detail.error_message ?? detail.error_code}
            kind={detail.kind}
            brandId={brandId}
          />
        )}
      </div>

      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap items-start gap-3">
          <DownloadButton
            fileUrl={detail.video_url ?? detail.image_url}
            downloadFilename={detail.download_filename}
            label={isVideo ? 'Download MP4' : 'Download'}
            disabled={imageUnavailable}
          />
          {detail.kind === 'image' && detail.status === 'succeeded' && !imageUnavailable && (
            <Button asChild variant="outline">
              <Link href={makeVideoHref(brandId, detail.id)} className="no-underline">
                <Clapperboard aria-hidden />
                Make a video from this
              </Link>
            </Button>
          )}
          <Button
            type="button"
            variant="outline"
            onClick={() => setDialogOpen(true)}
            className="border-destructive/30 text-destructive hover:bg-destructive/5"
          >
            Delete
          </Button>
          {detail.download_filename && (
            <span className="self-center break-all font-mono text-[11px] text-muted-foreground">
              {detail.download_filename}
            </span>
          )}
        </div>
        {running && isVideo && (
          <p className="text-[12px] text-muted-foreground">
            Deleting a running video also asks Google to stop it.
          </p>
        )}
      </div>

      <DeleteGenerationDialog
        open={dialogOpen}
        onOpenChange={setDialogOpen}
        onConfirm={handleConfirmDelete}
        loading={deleting}
        error={deleteError}
      />
    </div>
  )
}

function Meta({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div>
      <h3 className="text-[13px] font-medium text-muted-foreground">{label}</h3>
      <p className={`mt-1 text-[14px] ${mono ? 'font-mono text-[13px]' : ''}`}>{value}</p>
    </div>
  )
}
