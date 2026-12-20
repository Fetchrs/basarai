'use client'
// PROTOTYPE (throwaway): mock video Generations mixed into the Brand's real History, for
// "How do videos show in History?". Nothing here is stored; ids start with "proto-".

import { useEffect, useRef, useState } from 'react'
import { Clapperboard, ImageIcon, Play } from 'lucide-react'
import { cn } from '@/lib/utils'
import type { GenerationHistoryItem, GenerationStatus } from '@/types'

export interface MockVideo {
  id: string
  prompt: string
  preset: string
  presetLabel: string
  vertical: boolean
  length: 4 | 8 | 12
  status: GenerationStatus
  poster: string | null
  clip: string | null
  startImageId: string | null
  startImageDeleted?: boolean
  errorMessage?: string
  createdAt: string
}

const ago = (min: number) => new Date(Date.now() - min * 60_000).toISOString()

export function mockVideos(images: GenerationHistoryItem[]): MockVideo[] {
  const firstImage = images.find((i) => i.status === 'succeeded' && i.image_url)
  return [
    { id: 'proto-v-running', prompt: 'A slow push-in on a steaming cup of coffee as morning light fills the café.', preset: 'tiktok_video', presetLabel: 'TikTok Video', vertical: true, length: 12, status: 'processing', poster: null, clip: null, startImageId: null, createdAt: ago(0.5) },
    { id: 'proto-v-reel', prompt: 'Fresh bread pulled from a stone oven, flour drifting in warm light, Arabic shop sign behind.', preset: 'instagram_reel', presetLabel: 'Instagram Reel', vertical: true, length: 8, status: 'succeeded', poster: '/prototype-video/c2_t2v_916_arabic_bg.poster.jpg', clip: '/prototype-video/vertical.mp4', startImageId: null, createdAt: ago(42) },
    { id: 'proto-v-start', prompt: 'Bring this product shot to life: gentle camera orbit, soft steam rising.', preset: 'youtube_video', presetLabel: 'YouTube Video', vertical: false, length: 8, status: 'succeeded', poster: '/prototype-video/c3_i2v_notask_bg.poster.jpg', clip: '/prototype-video/c3_i2v_notask_bg.mp4', startImageId: firstImage?.id ?? null, createdAt: ago(95) },
    { id: 'proto-v-failed', prompt: 'A famous footballer holding our new drink in a stadium.', preset: 'x_video', presetLabel: 'X Video', vertical: false, length: 4, status: 'failed', poster: null, clip: null, startImageId: null, errorMessage: "Google blocked this prompt. Videos can't show real people's names or likenesses. Remove the reference and try again. You weren't charged.", createdAt: ago(180) },
    { id: 'proto-v-orphan', prompt: 'Wide shot of the shop front at dusk, lights flicking on one by one.', preset: 'linkedin_video', presetLabel: 'LinkedIn Video', vertical: false, length: 4, status: 'succeeded', poster: '/prototype-video/c1_t2v_720_sync.poster.jpg', clip: '/prototype-video/landscape.mp4', startImageId: 'deleted', startImageDeleted: true, createdAt: ago(60 * 26) },
  ]
}

export type Entry =
  | { kind: 'image'; at: string; image: GenerationHistoryItem }
  | { kind: 'video'; at: string; video: MockVideo }

export function mergeEntries(images: GenerationHistoryItem[], kind: string | undefined): Entry[] {
  const all: Entry[] = [
    ...images.map((image) => ({ kind: 'image' as const, at: image.created_at, image })),
    ...mockVideos(images).map((video) => ({ kind: 'video' as const, at: video.createdAt, video })),
  ]
  return all
    .filter((e) => !kind || kind === 'all' || e.kind === kind)
    .sort((a, b) => b.at.localeCompare(a.at))
}

export const costOf = (s: number) => `≈ $${(0.0695 * s).toFixed(2)}`
export const sizeOf = (v: MockVideo) => (v.vertical ? '720 × 1280' : '1280 × 720')
export const lengthChip = (s: number) => `0:${String(s).padStart(2, '0')}`
export const downloadName = (brand: string, v: MockVideo) =>
  `${brand.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-${v.preset}-${v.createdAt.slice(0, 19).replace(/[-:]/g, '').replace('T', '-')}.mp4`

export function KindIcon({ kind, className }: { kind: 'image' | 'video'; className?: string }) {
  return kind === 'video' ? <Clapperboard className={cn('h-3.5 w-3.5', className)} /> : <ImageIcon className={cn('h-3.5 w-3.5', className)} />
}

// Poster frame; plays muted on hover (or always, with autoPlay).
export function VideoThumb({ video, autoPlay, className }: { video: MockVideo; autoPlay?: boolean; className?: string }) {
  const ref = useRef<HTMLVideoElement>(null)
  const [hover, setHover] = useState(false)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    if (autoPlay || hover) el.play().catch(() => {})
    else { el.pause(); el.currentTime = 0 }
  }, [hover, autoPlay])
  if (!video.clip) return null
  return (
    <div className={cn('relative h-full w-full', className)} onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}>
      {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
      <video ref={ref} src={video.clip} poster={video.poster ?? undefined} muted loop playsInline preload="none" className="h-full w-full object-cover" />
      {!hover && !autoPlay && (
        <span className="absolute inset-0 flex items-center justify-center">
          <span className="flex h-10 w-10 items-center justify-center rounded-full bg-slate-900/60 text-white"><Play className="h-4 w-4 fill-white" /></span>
        </span>
      )}
      <span className="absolute bottom-2 left-2 rounded bg-slate-900/75 px-1.5 py-0.5 font-mono text-[11px] text-white">{lengthChip(video.length)}</span>
    </div>
  )
}
