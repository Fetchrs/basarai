'use client'

import { useState } from 'react'
import { Clapperboard, Loader2 } from 'lucide-react'
import { DownloadButton } from '@/components/generation/download-button'
import { ErrorMessage } from '@/components/generation/error-message'
import { LogoModeSelector } from '@/components/generation/logo-mode-selector'
import { NoKeyNotice } from '@/components/generation/no-key-notice'
import { PromptInput } from '@/components/generation/prompt-input'
import { VideoPresetSelector } from '@/components/generation/video-preset-selector'
import { VideoStage } from '@/components/generation/video-stage'
import { Button } from '@/components/ui/button'
import { Eyebrow } from '@/components/ui/eyebrow'
import { SegmentedControl } from '@/components/ui/segmented-control'
import { useActiveKeys } from '@/hooks/use-active-keys'
import { useGenerate } from '@/hooks/use-generate'
import { PLATFORM_PRESETS } from '@/lib/presets'
import { costEstimateText, VIDEO_LENGTHS, videoCostEstimateUsd, videoLengthLabel } from '@/lib/video'
import type { LogoMode, VideoLength, VideoPreset } from '@/types'

interface VideoFormProps {
  brandId: string
  brandHasLogo: boolean
}

export function VideoForm({ brandId, brandHasLogo }: VideoFormProps) {
  const [prompt, setPrompt] = useState('')
  const [preset, setPreset] = useState<VideoPreset>('instagram_reel')
  const [length, setLength] = useState<VideoLength>(8)
  const [logoMode, setLogoMode] = useState<LogoMode>('none')

  const { activeKeys, loading: keysLoading, error: keysError } = useActiveKeys(brandId)
  const { state, generate, reset } = useGenerate(brandId, 'generate-video')

  const trimmedLen = prompt.trim().length
  const submitting = state.status === 'submitting'
  const disabled =
    submitting || trimmedLen < 3 || trimmedLen > 4000 || !activeKeys.geminiActive

  const presetInfo = PLATFORM_PRESETS[preset]
  const result = state.status === 'success' ? state.result : null
  const stageStatus = submitting ? 'generating' : result ? 'done' : 'empty'
  const costEstimate = costEstimateText(videoCostEstimateUsd(length))

  // The stage shows the finished video until the form asks for a different one.
  function change(apply: () => void) {
    if (result) reset()
    apply()
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (disabled) return
    await generate({
      prompt: prompt.trim(),
      platform_preset: preset,
      length_seconds: length,
      logo_mode: logoMode,
    })
  }

  return (
    <div className="grid gap-[22px] xl:grid-cols-[minmax(360px,430px)_1fr] xl:items-start">
      <form onSubmit={handleSubmit} className="flex flex-col gap-[13px]">
        <div>
          <h1 className="text-[30px] font-semibold leading-[1.16] tracking-tight">Make a video</h1>
          <p className="mt-1 text-[14px] text-muted-foreground">
            One short clip from your prompt, made with Gemini.
          </p>
        </div>
        <PromptInput
          value={prompt}
          onChange={setPrompt}
          placeholder="Describe the video…"
          disabled={submitting}
        />
        <VideoPresetSelector
          value={preset}
          onChange={(next) => change(() => setPreset(next))}
          disabled={submitting}
        />
        <div className="flex flex-col gap-2">
          <Eyebrow>Length</Eyebrow>
          <SegmentedControl
            aria-label="Length"
            className="self-start"
            value={String(length)}
            onChange={(next) => change(() => setLength(Number(next) as VideoLength))}
            options={VIDEO_LENGTHS.map((l) => ({ value: String(l), label: videoLengthLabel(l) }))}
            disabled={submitting}
          />
        </div>
        <LogoModeSelector
          value={logoMode}
          onChange={(next) => change(() => setLogoMode(next))}
          brandHasLogo={brandHasLogo}
          brandId={brandId}
          disabled={submitting}
        />
        {!keysLoading && !keysError && !activeKeys.geminiActive && (
          <NoKeyNotice provider="gemini" brandId={brandId} />
        )}
        <Button type="submit" size="lg" className="w-full" disabled={disabled}>
          {submitting ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              Making your video…
            </>
          ) : (
            <>
              <Clapperboard className="h-4 w-4" />
              Make video · {costEstimate} on your Gemini bill
            </>
          )}
        </Button>
        {state.status === 'error' && (
          <ErrorMessage code={state.code} message={state.message} brandId={brandId} />
        )}
      </form>

      <div className="flex min-w-0 flex-col gap-3">
        <VideoStage
          status={stageStatus}
          preset={presetInfo}
          length={length}
          brandId={brandId}
          videoUrl={result?.video_url}
          videoLabel={result?.prompt}
        />
        <div className="flex items-start justify-between gap-3">
          <p className="font-mono text-[12px] text-muted-foreground">
            {presetInfo.width} × {presetInfo.height} · {length}s · Gemini · {costEstimate}
          </p>
          <DownloadButton
            fileUrl={result?.video_url ?? null}
            downloadFilename={result?.download_filename ?? null}
            label="Download MP4"
          />
        </div>
      </div>
    </div>
  )
}
