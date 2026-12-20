'use client'
// PROTOTYPE (throwaway): the detail page for a mock video Generation.

import Link from 'next/link'
import { ArrowLeft, Clapperboard, Download, Loader2 } from 'lucide-react'
import { useGenerationHistory } from '@/hooks/use-generation-history'
import { useBrand } from '@/hooks/use-brand'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Notice } from '@/components/ui/notice'
import { costOf, downloadName, mockVideos, sizeOf } from './mock'

export function VideoDetailPrototype({ brandId, generationId, backSearch }: { brandId: string; generationId: string; backSearch?: string }) {
  const { items, loading } = useGenerationHistory(brandId)
  const { brand } = useBrand(brandId)
  if (loading) return <Loader2 className="mx-auto mt-20 h-6 w-6 animate-spin text-muted-foreground" />
  const v = mockVideos(items).find((x) => x.id === generationId)
  if (!v) return <p>Mock video not found.</p>
  const start = items.find((i) => i.id === v.startImageId)
  const backHref = `/${brandId}/history${backSearch ? `?${backSearch}` : ''}`

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-6">
      <Link href={backHref} className="inline-flex items-center gap-1 text-[13px] text-muted-foreground no-underline hover:text-brand">
        <ArrowLeft className="h-3.5 w-3.5" />Back to History
      </Link>

      {v.status === 'succeeded' && v.clip && (
        <div className="flex justify-center overflow-hidden rounded-xl border bg-slate-950 shadow-art">
          {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
          <video src={v.clip} poster={v.poster ?? undefined} controls playsInline className={v.vertical ? 'max-h-[620px]' : 'w-full'} />
        </div>
      )}
      {v.status === 'processing' && (
        <div className="flex min-h-64 flex-col items-center justify-center gap-2 rounded-lg border border-dashed bg-surface-sunken p-6 text-center text-[13px] text-muted-foreground">
          <Loader2 className="h-5 w-5 animate-spin" />
          This video is still being made. Usually under a minute, sometimes a few. This page updates when it finishes.
        </div>
      )}

      <div className="flex flex-col gap-4">
        <div>
          <h3 className="text-[13px] font-medium text-muted-foreground">Prompt</h3>
          <p className="mt-1 break-words text-[14px]">{v.prompt}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Badge variant="muted" className="gap-1 normal-case tracking-normal"><Clapperboard className="h-3 w-3" />Video</Badge>
          <Badge variant="muted" className="normal-case tracking-normal">gemini</Badge>
          <Badge variant="muted" className="normal-case tracking-normal">{v.presetLabel}</Badge>
          <Badge variant="muted" className="normal-case tracking-normal">{v.status}</Badge>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Meta label="Model" value="gemini-omni-1.2-flash" />
          <Meta label="Size" value={sizeOf(v)} mono />
          <Meta label="Length" value={`${v.length} seconds`} />
          <Meta label="Cost Estimate" value={`${costOf(v.length)} on your Gemini bill`} />
          <Meta label="Logo mode" value="none" />
          <Meta label="Created" value={new Date(v.createdAt).toLocaleString()} />
        </div>
        <div>
          <h3 className="text-[13px] font-medium text-muted-foreground">Start Image</h3>
          {v.startImageDeleted ? (
            <p className="mt-1 text-[13px] text-muted-foreground">Made from an image that has since been deleted.</p>
          ) : start ? (
            <Link href={`/${brandId}/history/${start.id}`} className="mt-1 inline-flex items-center gap-3 rounded-md border p-2 no-underline hover:bg-muted">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={start.image_url!} alt="" className="h-14 w-14 rounded object-cover" />
              <span className="line-clamp-2 max-w-[360px] text-[13px]">{start.prompt_excerpt}</span>
            </Link>
          ) : (
            <p className="mt-1 text-[13px] text-muted-foreground">None, made from the prompt alone.</p>
          )}
        </div>
        {v.status === 'failed' && <Notice variant="danger">{v.errorMessage}</Notice>}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Button disabled={v.status !== 'succeeded'}><Download className="h-4 w-4" />Download MP4</Button>
        <Button variant="outline" className="border-destructive/30 text-destructive hover:bg-destructive/5">Delete</Button>
        {v.status === 'succeeded' && <span className="font-mono text-[11px] text-muted-foreground">{downloadName(brand?.name ?? 'brand', v)}</span>}
      </div>
      {v.status === 'processing' && <p className="text-[12px] text-muted-foreground">Deleting a running video also asks Google to stop it.</p>}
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
