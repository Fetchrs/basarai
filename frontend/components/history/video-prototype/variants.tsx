'use client'
// PROTOTYPE (throwaway): three ways to show videos in History, on the real /history route.
// A: same square grid, video tiles marked and playing on hover, plus a Kind filter.
// B: a gallery that keeps each Generation's real shape, videos playing silently.
// C: a dense list with inline playback, no detail page needed for a quick look.

import { Fragment, useState } from 'react'
import Link from 'next/link'
import { ChevronDown, ChevronRight, Download, Loader2, TriangleAlert } from 'lucide-react'
import type { GenerationHistoryItem } from '@/types'
import type { DeleteGenerationOutcome } from '@/hooks/use-delete-generation'
import { HistoryCard } from '@/components/history/history-card'
import { Badge } from '@/components/ui/badge'
import { SegmentedControl } from '@/components/ui/segmented-control'
import { PLATFORM_PRESETS } from '@/lib/presets'
import { cn } from '@/lib/utils'
import { KindIcon, VideoThumb, costOf, lengthChip, type Entry, type MockVideo } from './mock'

export interface VariantProps {
  entries: Entry[]
  brandId: string
  search?: string
  kind: string
  onKind: (k: string) => void
  counts: { all: number; image: number; video: number }
  onDelete: (id: string) => Promise<DeleteGenerationOutcome>
}

const detailHref = (brandId: string, id: string, search?: string) => `/${brandId}/history/${id}${search ? `?${search}` : ''}`

export function KindFilter({ kind, onKind }: { kind: string; onKind: (k: string) => void }) {
  return (
    <SegmentedControl
      aria-label="Kind"
      value={kind as 'all' | 'image' | 'video'}
      onChange={onKind}
      options={[{ value: 'all', label: 'All' }, { value: 'image', label: 'Images' }, { value: 'video', label: 'Videos' }]}
    />
  )
}

function VideoTileBody({ v }: { v: MockVideo }) {
  if (v.status === 'succeeded') return <VideoThumb video={v} />
  if (v.status === 'failed')
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 p-4 text-center">
        <TriangleAlert className="h-5 w-5 text-muted-foreground" /><span className="text-[12px] text-muted-foreground">Failed</span>
      </div>
    )
  return (
    <div className="flex h-full flex-col items-center justify-center gap-2 p-4 text-center">
      <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
      <span className="text-[12px] text-muted-foreground">Making video…<br />usually under a minute</span>
    </div>
  )
}

// ── A ──────────────────────────────────────────────────────────────────────
export function VariantA({ entries, brandId, search, kind, onKind, onDelete }: VariantProps) {
  return (
    <div className="flex flex-col gap-4">
      <KindFilter kind={kind} onKind={onKind} />
      <div className="grid grid-cols-[repeat(auto-fill,minmax(196px,1fr))] gap-[11px]">
        {entries.map((e) =>
          e.kind === 'image' ? (
            <HistoryCard key={e.image.id} item={e.image} brandId={brandId} search={search} onDelete={onDelete} />
          ) : (
            <Link key={e.video.id} href={detailHref(brandId, e.video.id, search)} className="block overflow-hidden rounded-lg border bg-card no-underline transition-shadow hover:shadow-md">
              <div className="aspect-square w-full overflow-hidden bg-surface-sunken"><VideoTileBody v={e.video} /></div>
              <div className="p-3">
                <p className="line-clamp-2 break-words text-[12px] leading-snug">{e.video.prompt}</p>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  <Badge variant="muted" className="gap-1 normal-case tracking-normal"><KindIcon kind="video" className="h-3 w-3" />Video</Badge>
                  <Badge variant="muted" className="normal-case tracking-normal">{e.video.presetLabel}</Badge>
                  <Badge variant="muted" className="normal-case tracking-normal">{e.video.status}</Badge>
                </div>
                {e.video.errorMessage && <p className="mt-1.5 line-clamp-1 text-[12px] text-destructive">{e.video.errorMessage}</p>}
                <p className="mt-1.5 text-[12px] text-muted-foreground">{new Date(e.at).toLocaleDateString()} · {costOf(e.video.length)}</p>
              </div>
            </Link>
          ),
        )}
      </div>
    </div>
  )
}

// ── B ──────────────────────────────────────────────────────────────────────
function ratioOf(e: Entry) {
  if (e.kind === 'video') return e.video.vertical ? 9 / 16 : 16 / 9
  return e.image.width / e.image.height
}

export function VariantB({ entries, brandId, search, kind, onKind, counts }: VariantProps) {
  const ROW = 240
  return (
    <div className="flex flex-col gap-4">
      <div className="flex gap-5 border-b text-[14px]">
        {(['all', 'image', 'video'] as const).map((k) => (
          <button key={k} type="button" onClick={() => onKind(k)} className={cn('-mb-px border-b-2 pb-2', kind === k ? 'border-brand font-medium text-brand' : 'border-transparent text-muted-foreground')}>
            {k === 'all' ? 'Everything' : k === 'image' ? 'Images' : 'Videos'} <span className="font-mono text-[12px]">{counts[k]}</span>
          </button>
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        {entries.map((e) => {
          const id = e.kind === 'image' ? e.image.id : e.video.id
          return (
            <Link key={id} href={detailHref(brandId, id, search)} title={e.kind === 'image' ? e.image.prompt_excerpt : e.video.prompt} className="group relative overflow-hidden rounded-md bg-surface-sunken" style={{ height: ROW, width: Math.round(ROW * ratioOf(e)) }}>
              {e.kind === 'image' ? (
                e.image.image_url ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={e.image.image_url} alt="" className="h-full w-full object-cover" />
                ) : (
                  <ImagePlaceholder item={e.image} />
                )
              ) : e.video.status === 'succeeded' ? (
                <VideoThumb video={e.video} autoPlay />
              ) : (
                <VideoTileBody v={e.video} />
              )}
              <span className="absolute left-2 top-2 flex items-center gap-1 rounded bg-white/85 px-1.5 py-0.5 text-[11px] text-slate-800">
                <KindIcon kind={e.kind} className="h-3 w-3" />{e.kind === 'video' ? e.video.presetLabel : PLATFORM_PRESETS[e.image.platform_preset]?.label}
              </span>
            </Link>
          )
        })}
      </div>
    </div>
  )
}

function ImagePlaceholder({ item }: { item: GenerationHistoryItem }) {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-2 p-3 text-center text-[12px] text-muted-foreground">
      {item.status === 'failed' ? <TriangleAlert className="h-5 w-5" /> : <Loader2 className="h-5 w-5 animate-spin" />}
      {item.status === 'failed' ? 'Failed' : 'In progress'}
    </div>
  )
}

// ── C ──────────────────────────────────────────────────────────────────────
export function VariantC({ entries, brandId, search, kind, onKind }: VariantProps) {
  const [open, setOpen] = useState<string | null>(null)
  return (
    <div className="overflow-hidden rounded-lg border">
      <table className="w-full text-left text-[13px]">
        <thead className="bg-muted/50 text-[12px] text-muted-foreground">
          <tr>
            <th className="w-8" />
            <th className="p-2">Preview</th>
            <th className="p-2">Prompt</th>
            <th className="p-2">
              <select value={kind} onChange={(e) => onKind(e.target.value)} className="bg-transparent font-medium">
                <option value="all">Kind: all</option><option value="image">Images</option><option value="video">Videos</option>
              </select>
            </th>
            <th className="p-2">Preset</th>
            <th className="p-2">Length · cost</th>
            <th className="p-2">Status</th>
            <th className="p-2">Created</th>
            <th className="p-2" />
          </tr>
        </thead>
        <tbody>
          {entries.map((e) => {
            const id = e.kind === 'image' ? e.image.id : e.video.id
            const isOpen = open === id
            const v = e.kind === 'video' ? e.video : null
            return (
              <Fragment key={id}>
                <tr className="border-t align-middle hover:bg-muted/30">
                  <td className="pl-2">
                    {v?.status === 'succeeded' && (
                      <button type="button" onClick={() => setOpen(isOpen ? null : id)} aria-label="Play here">
                        {isOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                      </button>
                    )}
                  </td>
                  <td className="p-2">
                    <div className="h-12 w-12 overflow-hidden rounded bg-surface-sunken">
                      {e.kind === 'image' && e.image.image_url && (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img src={e.image.image_url} alt="" className="h-full w-full object-cover" />
                      )}
                      {v?.poster && (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img src={v.poster} alt="" className="h-full w-full object-cover" />
                      )}
                      {v && !v.poster && <div className="flex h-full items-center justify-center">{v.status === 'failed' ? <TriangleAlert className="h-4 w-4 text-muted-foreground" /> : <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />}</div>}
                    </div>
                  </td>
                  <td className="max-w-[320px] p-2">
                    <Link href={detailHref(brandId, id, search)} className="line-clamp-2 text-foreground no-underline hover:text-brand">{e.kind === 'image' ? e.image.prompt_excerpt : v!.prompt}</Link>
                    {v?.errorMessage && <p className="line-clamp-1 text-[12px] text-destructive">{v.errorMessage}</p>}
                  </td>
                  <td className="p-2"><span className="inline-flex items-center gap-1"><KindIcon kind={e.kind} />{e.kind === 'video' ? 'Video' : 'Image'}</span></td>
                  <td className="p-2">{e.kind === 'video' ? e.video.presetLabel : PLATFORM_PRESETS[e.image.platform_preset]?.label}</td>
                  <td className="p-2 font-mono text-[12px]">{v ? `${lengthChip(v.length)} · ${costOf(v.length)}` : '—'}</td>
                  <td className="p-2">{e.kind === 'image' ? e.image.status : v!.status}</td>
                  <td className="p-2 text-muted-foreground">{new Date(e.at).toLocaleDateString()}</td>
                  <td className="p-2">{(v?.status === 'succeeded' || (e.kind === 'image' && e.image.image_url)) && <Download className="h-4 w-4 text-muted-foreground" />}</td>
                </tr>
                {isOpen && v && (
                  <tr className="bg-slate-950">
                    <td colSpan={9} className="p-4">
                      {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
                      <video src={v.clip!} poster={v.poster ?? undefined} controls autoPlay className={cn('mx-auto', v.vertical ? 'max-h-[460px]' : 'max-h-[360px]')} />
                    </td>
                  </tr>
                )}
              </Fragment>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
