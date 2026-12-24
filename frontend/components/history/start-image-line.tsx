'use client'

import Link from 'next/link'
import { useGenerationDetail } from '@/hooks/use-generation-detail'

interface StartImageLineProps {
  brandId: string
  startImageId: string | null
  backSearch?: string
}

/** Where a video came from: its Start Image, a deleted one, or the prompt alone. */
export function StartImageLine({ brandId, startImageId, backSearch }: StartImageLineProps) {
  return (
    <div>
      <h3 className="text-[13px] font-medium text-muted-foreground">Start Image</h3>
      {startImageId ? (
        <StartImageLink brandId={brandId} startImageId={startImageId} backSearch={backSearch} />
      ) : (
        <p className="mt-1 text-[14px]">None, made from the prompt alone</p>
      )}
    </div>
  )
}

function StartImageLink({
  brandId,
  startImageId,
  backSearch,
}: StartImageLineProps & { startImageId: string }) {
  // The video keeps its Start Image's id after the image is deleted, so only reading it tells.
  const { detail, loading, notFound } = useGenerationDetail(brandId, startImageId)

  if (loading) return <p className="mt-1 text-[14px] text-muted-foreground">Loading…</p>
  if (notFound) {
    return <p className="mt-1 text-[14px]">Made from an image that has since been deleted</p>
  }
  return (
    <Link
      href={`/${brandId}/history/${startImageId}${backSearch ? `?${backSearch}` : ''}`}
      className="mt-1 inline-flex max-w-full items-center gap-3 rounded-md border p-2 no-underline hover:bg-muted"
    >
      {detail?.image_url && (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={detail.image_url} alt="" className="h-14 w-14 shrink-0 rounded-sm object-cover" />
      )}
      <span className="line-clamp-2 max-w-[360px] break-words text-[13px]">
        {detail?.prompt ?? 'View the Start Image'}
      </span>
    </Link>
  )
}
