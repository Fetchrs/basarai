'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { Loader2 } from 'lucide-react'
import { StageFrame, type CanvasStatus } from '@/components/generation/canvas-stage'
import type { PresetInfo } from '@/lib/presets'
import { elapsedText } from '@/lib/video'
import type { VideoLength } from '@/types'

interface VideoStageProps {
  status: CanvasStatus
  preset: PresetInfo
  length: VideoLength
  brandId: string
  videoUrl?: string | null
  videoLabel?: string
}

export function VideoStage({
  status, preset, length, brandId, videoUrl, videoLabel,
}: VideoStageProps) {
  return (
    <StageFrame status={status} width={preset.width} height={preset.height}>
      {status === 'empty' && (
        <div className="flex h-full flex-col items-center justify-center gap-2 px-6 text-center">
          <p className="text-[14px] font-medium">{preset.label}</p>
          <p className="font-mono text-[12px] text-muted-foreground">
            {preset.width} × {preset.height} · {length}s
          </p>
        </div>
      )}
      {status === 'generating' && <Running brandId={brandId} />}
      {status === 'done' && videoUrl && (
        <video
          src={videoUrl}
          aria-label={videoLabel}
          className="h-full w-full animate-basar-reveal object-cover"
          controls
          autoPlay
          muted
          loop
          playsInline
        />
      )}
    </StageFrame>
  )
}

/** Counts from when it appears, which is when the video starts. */
function Running({ brandId }: { brandId: string }) {
  const [seconds, setSeconds] = useState(0)

  useEffect(() => {
    const startedAt = Date.now()
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - startedAt) / 1000)), 1000)
    return () => clearInterval(timer)
  }, [])

  return (
    <div className="flex h-full flex-col items-center justify-center gap-2 bg-card px-6 text-center">
      <Loader2 className="h-6 w-6 animate-spin text-brand" />
      <p className="text-[14px] font-medium tabular-nums">
        Making your video · {elapsedText(seconds)}
      </p>
      <p className="text-[12px] text-muted-foreground">
        Usually under a minute. You can leave this page; it will be in{' '}
        <Link href={`/${brandId}/history`} className="underline underline-offset-2">
          History
        </Link>
        .
      </p>
    </div>
  )
}
