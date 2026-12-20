'use client'
// PROTOTYPE (throwaway) Variant A: "Image | Video" switch at the top of today's Generate page.
// Video mode keeps the same two-column shape: form left, stage right.

import { useState } from 'react'
import Link from 'next/link'
import { Clapperboard, Download, Loader2 } from 'lucide-react'
import { GeneratorForm } from '@/components/generation/generator-form'
import { PromptInput } from '@/components/generation/prompt-input'
import { LogoModeSelector } from '@/components/generation/logo-mode-selector'
import { Button } from '@/components/ui/button'
import { Eyebrow } from '@/components/ui/eyebrow'
import { SegmentedControl } from '@/components/ui/segmented-control'
import { cn } from '@/lib/utils'
import type { LogoMode } from '@/types'
import {
  ErrorBox, LANDSCAPE, LENGTHS, NoVideoAccess, VERTICAL, VIDEO_PRESETS, VideoPlayer, costOf, fmt,
  scenarioError, sizeOf, useSimulatedRun, type Length, type Scenario, type VideoPreset,
} from './shared'
import { StartImageStrip, cropWarning, useBrandImages } from './start-image-picker'

interface Props { brandId: string; brandName: string; brandHasLogo: boolean; scenario: Scenario }

export function VariantA(props: Props) {
  const [kind, setKind] = useState<'image' | 'video'>('video')
  return (
    <div className="flex flex-col gap-4">
      <SegmentedControl
        aria-label="Make"
        value={kind}
        onChange={setKind}
        className="w-[240px]"
        options={[{ value: 'image', label: 'Image' }, { value: 'video', label: 'Video' }]}
      />
      {kind === 'image' ? (
        <GeneratorForm brandId={props.brandId} brandName={props.brandName} brandHasLogo={props.brandHasLogo} />
      ) : (
        <VideoForm {...props} />
      )}
    </div>
  )
}

function VideoForm({ brandId, brandName, brandHasLogo, scenario }: Props) {
  const [prompt, setPrompt] = useState('')
  const [preset, setPreset] = useState<VideoPreset>('instagram_reel')
  const [length, setLength] = useState<Length>(8)
  const [logoMode, setLogoMode] = useState<LogoMode>('none')
  const [startId, setStartId] = useState<string | null>(null)
  const { images } = useBrandImages(brandId)
  const run = useSimulatedRun(scenario)
  const blocked = scenario === 'no_gemini' || scenario === 'free_key'
  const running = run.phase === 'running'
  const error = scenarioError(scenario)
  const start = images.find((i) => i.id === startId)
  const warn = cropWarning(start, VIDEO_PRESETS[preset].vertical)
  const vertical = VIDEO_PRESETS[preset].vertical

  return (
    <div className="grid gap-[22px] xl:grid-cols-[minmax(360px,430px)_1fr] xl:items-start">
      <form className="flex flex-col gap-[13px]" onSubmit={(e) => { e.preventDefault(); run.start() }}>
        <div>
          <h1 className="text-[30px] font-semibold leading-[1.16] tracking-tight">Make a video</h1>
          <p className="mt-1 text-[14px] text-muted-foreground">One short clip in {brandName}&apos;s voice, made with Gemini.</p>
        </div>
        {blocked && <NoVideoAccess scenario={scenario} brandId={brandId} />}
        <fieldset disabled={blocked || running} className="flex flex-col gap-[13px] disabled:opacity-60">
          <PromptInput value={prompt} onChange={setPrompt} />
          <div className="flex flex-col gap-2">
            <Eyebrow>Start from an image (optional)</Eyebrow>
            <StartImageStrip images={images} value={startId} onChange={setStartId} />
            {warn && <p className="text-[12px] text-amber-700">{warn}</p>}
          </div>
          <div className="flex flex-col gap-2">
            <Eyebrow>Platform</Eyebrow>
            {[['Vertical 9:16', VERTICAL], ['Landscape 16:9', LANDSCAPE]].map(([title, list]) => (
              <div key={title as string} className="flex flex-wrap items-center gap-2">
                <span className="w-[96px] text-[12px] text-muted-foreground">{title as string}</span>
                {(list as VideoPreset[]).map((p) => (
                  <button
                    key={p}
                    type="button"
                    onClick={() => setPreset(p)}
                    className={cn('rounded-full border px-3 py-1 text-[13px]', preset === p ? 'border-brand bg-brand-weak text-brand' : 'border-border')}
                  >
                    {VIDEO_PRESETS[p].label}
                  </button>
                ))}
              </div>
            ))}
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="flex flex-col gap-2">
              <Eyebrow>Length</Eyebrow>
              <SegmentedControl
                aria-label="Length"
                value={String(length) as '4' | '8' | '12'}
                onChange={(v) => setLength(Number(v) as Length)}
                options={LENGTHS.map((l) => ({ value: String(l) as '4' | '8' | '12', label: `${l}s` }))}
              />
            </div>
            <LogoModeSelector value={logoMode} onChange={setLogoMode} brandHasLogo={brandHasLogo} brandId={brandId} />
          </div>
          <Button type="submit" size="lg" className="w-full">
            {running ? <><Loader2 className="h-4 w-4 animate-spin" />Making your video…</> : <><Clapperboard className="h-4 w-4" />Make video · {costOf(length)} on your Gemini bill</>}
          </Button>
        </fieldset>
        {error && <ErrorBox code={error} />}
      </form>

      <div className="flex min-w-0 flex-col gap-3">
        <div className="flex min-h-[460px] items-center justify-center rounded-xl bg-[hsl(var(--surface-sunken))] p-6">
          <div
            className="relative flex items-center justify-center overflow-hidden rounded-lg border bg-card"
            style={{ aspectRatio: vertical ? '9 / 16' : '16 / 9', width: vertical ? 'min(100%, 315px)' : 'min(100%, 640px)' }}
          >
            {run.phase === 'done' ? (
              <VideoPlayer preset={preset} className="h-full w-full object-cover" />
            ) : running ? (
              <div className="flex flex-col items-center gap-2 px-6 text-center">
                <Loader2 className="h-6 w-6 animate-spin text-brand" />
                <p className="text-[14px] font-medium">Making your video · {fmt(run.elapsed)}</p>
                <p className="text-[12px] text-muted-foreground">Usually under a minute. You can leave this page; it will be in <Link href={`/${brandId}/history`} className="underline">History</Link>.</p>
              </div>
            ) : (
              <p className="px-6 text-center text-[13px] text-muted-foreground">{VIDEO_PRESETS[preset].label} · {sizeOf(preset)} · {length}s</p>
            )}
          </div>
        </div>
        <div className="flex items-center justify-between">
          <p className="font-mono text-[12px] text-muted-foreground">{sizeOf(preset)} · {length}s · Gemini · {costOf(length)}</p>
          <Button type="button" variant={run.phase === 'done' ? 'default' : 'secondary'} disabled={run.phase !== 'done'}>
            <Download className="h-4 w-4" />Download MP4
          </Button>
        </div>
      </div>
    </div>
  )
}
