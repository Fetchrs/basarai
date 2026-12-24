'use client'

import { useEffect, useState } from 'react'
import { Clapperboard, Loader2 } from 'lucide-react'
import { DownloadButton } from '@/components/generation/download-button'
import { ErrorMessage, UnreachableNotice } from '@/components/generation/error-message'
import { LogoModeSelector } from '@/components/generation/logo-mode-selector'
import { PromptInput } from '@/components/generation/prompt-input'
import { StartImageStrip } from '@/components/generation/start-image-strip'
import { VideoAccessNotice } from '@/components/generation/video-access-notice'
import { VideoPresetSelector } from '@/components/generation/video-preset-selector'
import { VideoStage } from '@/components/generation/video-stage'
import { Button } from '@/components/ui/button'
import { Eyebrow } from '@/components/ui/eyebrow'
import { Notice } from '@/components/ui/notice'
import { SegmentedControl } from '@/components/ui/segmented-control'
import { useActiveKeys } from '@/hooks/use-active-keys'
import { useGenerate } from '@/hooks/use-generate'
import { videoBlock } from '@/lib/active-keys'
import { apiRequest } from '@/lib/api'
import { PLATFORM_PRESETS } from '@/lib/presets'
import { cropWarning, type StartImage } from '@/lib/start-image'
import { costEstimateText, videoLengthLabel } from '@/lib/video'
import type { LogoMode, VideoLength, VideoLengthChoice, VideoPreset } from '@/types'

interface VideoFormProps {
  brandId: string
  brandHasLogo: boolean
  /** The lengths on offer. */
  lengths: VideoLengthChoice[]
  initialStartImage: StartImage | null
  /** Whether the form is on screen. */
  shown: boolean
}

export function VideoForm({
  brandId, brandHasLogo, lengths, initialStartImage, shown,
}: VideoFormProps) {
  const [prompt, setPrompt] = useState('')
  const [startImage, setStartImage] = useState(initialStartImage)
  const [preset, setPreset] = useState<VideoPreset>('instagram_reel')
  const [seconds, setSeconds] = useState<VideoLength>(8)
  const [logoMode, setLogoMode] = useState<LogoMode>('none')

  const {
    activeKeys, loading: keysLoading, error: keysError, refetch: refetchKeys,
  } = useActiveKeys(brandId)
  const { state, generate, reset } = useGenerate(brandId, 'generate-video')

  const trimmedLen = prompt.trim().length
  const submitting = state.status === 'submitting'
  const block = videoBlock({ activeKeys, loading: keysLoading, error: keysError })
  const fieldsDisabled = submitting || block !== null
  const disabled = fieldsDisabled || keysLoading || trimmedLen < 3 || trimmedLen > 4000

  const presetInfo = PLATFORM_PRESETS[preset]
  const length = lengths.find((choice) => choice.seconds === seconds) ?? lengths[0]
  const result = state.status === 'success' ? state.result : null
  const stageStatus = submitting ? 'generating' : result ? 'done' : 'empty'
  const costEstimate = costEstimateText(length.cost_estimate_usd)

  // This failure flagged the key, so read the keys again to show the notice.
  const keyFailed = state.status === 'error' && state.code === 'VIDEO_NOT_AVAILABLE'
  useEffect(() => {
    if (keyFailed) refetchKeys()
  }, [keyFailed, refetchKeys])

  async function checkVideoAccessAgain() {
    await apiRequest(
      `/brands/${brandId}/keys/${activeKeys.geminiKeyIdWithoutVideo}/check-video-access-again`,
      { method: 'POST' },
    )
    if (keyFailed) reset()
    await refetchKeys()
  }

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
      length_seconds: length.seconds,
      start_image_generation_id: startImage?.id ?? null,
      logo_mode: logoMode,
    })
  }

  return (
    <div className="grid gap-[22px] xl:grid-cols-[minmax(360px,430px)_1fr] xl:items-start">
      <form onSubmit={handleSubmit} className="flex min-w-0 flex-col gap-[13px]">
        <div>
          <h1 className="text-[30px] font-semibold leading-[1.16] tracking-tight">Make a video</h1>
          <p className="mt-1 text-[14px] text-muted-foreground">
            One short clip from your prompt, made with Gemini.
          </p>
        </div>
        {block && (
          <VideoAccessNotice
            brandId={brandId}
            block={block}
            onCheckAgain={checkVideoAccessAgain}
            onReloadKeys={refetchKeys}
          />
        )}
        <PromptInput
          value={prompt}
          onChange={setPrompt}
          placeholder="Describe the video…"
          disabled={fieldsDisabled}
        />
        {/* Mounted only while shown, so it lists an image just made on the Image side. */}
        {shown && (
          <StartImageStrip
            brandId={brandId}
            value={startImage}
            onChange={(next) => change(() => setStartImage(next))}
            warning={startImage && cropWarning(startImage, presetInfo)}
            disabled={fieldsDisabled}
          />
        )}
        <VideoPresetSelector
          value={preset}
          onChange={(next) => change(() => setPreset(next))}
          disabled={fieldsDisabled}
        />
        <div className="flex flex-col gap-2">
          <Eyebrow>Length</Eyebrow>
          <SegmentedControl
            aria-label="Length"
            className="self-start"
            value={String(length.seconds)}
            onChange={(next) => change(() => setSeconds(Number(next) as VideoLength))}
            options={lengths.map((l) => ({ value: String(l.seconds), label: videoLengthLabel(l) }))}
            disabled={fieldsDisabled}
          />
        </div>
        <LogoModeSelector
          value={logoMode}
          onChange={(next) => change(() => setLogoMode(next))}
          brandHasLogo={brandHasLogo}
          brandId={brandId}
          disabled={fieldsDisabled}
        />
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
        {state.status === 'submitting' && state.unreachable && <UnreachableNotice kind="video" />}
        {state.status === 'error' && (
          <ErrorMessage code={state.code} message={state.message} kind="video" brandId={brandId} />
        )}
      </form>

      <div className="flex min-w-0 flex-col gap-3">
        <VideoStage
          status={stageStatus}
          preset={presetInfo}
          length={length.seconds}
          brandId={brandId}
          videoUrl={result?.video_url}
          videoLabel={result?.prompt}
        />
        {state.status === 'success' &&
          state.newWarnings.map((warning) => (
            <Notice key={warning} variant="warning">{warning}</Notice>
          ))}
        <div className="flex items-start justify-between gap-3">
          <p className="font-mono text-[12px] text-muted-foreground">
            {presetInfo.width} × {presetInfo.height} · {length.seconds}s · Gemini · {costEstimate}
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
