'use client'
// PROTOTYPE (throwaway) Variant C: a separate three-step video studio, then a run timeline that
// mirrors the run model (sent → making → saving → ready).

import { useState } from 'react'
import Link from 'next/link'
import { Check, Clapperboard, Loader2, Smartphone, Monitor } from 'lucide-react'
import { PromptInput } from '@/components/generation/prompt-input'
import { LogoModeSelector } from '@/components/generation/logo-mode-selector'
import { Button } from '@/components/ui/button'
import { Eyebrow } from '@/components/ui/eyebrow'
import { cn } from '@/lib/utils'
import type { LogoMode } from '@/types'
import {
  ErrorBox, LANDSCAPE, LENGTHS, NoVideoAccess, RUN_STEPS, VERTICAL, VIDEO_PRESETS, VideoPlayer, costOf, fmt,
  scenarioError, sizeOf, useSimulatedRun, type Length, type Scenario, type VideoPreset,
} from './shared'
import { StartImageStrip, cropWarning, useBrandImages } from './start-image-picker'

interface Props { brandId: string; brandName: string; brandHasLogo: boolean; scenario: Scenario }
const STEPS = ['Where it runs', 'What happens', 'Review'] as const

export function VariantC({ brandId, brandName, brandHasLogo, scenario }: Props) {
  const [stepIx, setStepIx] = useState(0)
  const [preset, setPreset] = useState<VideoPreset>('instagram_reel')
  const [prompt, setPrompt] = useState('')
  const [length, setLength] = useState<Length>(8)
  const [logoMode, setLogoMode] = useState<LogoMode>('none')
  const [startId, setStartId] = useState<string | null>(null)
  const { images } = useBrandImages(brandId)
  const run = useSimulatedRun(scenario)
  const blocked = scenario === 'no_gemini' || scenario === 'free_key'
  const error = scenarioError(scenario)
  const warn = cropWarning(images.find((i) => i.id === startId), VIDEO_PRESETS[preset].vertical)

  if (run.phase !== 'idle') {
    return (
      <div className="mx-auto flex max-w-[860px] flex-col gap-6">
        <h1 className="text-[26px] font-semibold">{VIDEO_PRESETS[preset].label} for {brandName}</h1>
        <div className="grid gap-6 md:grid-cols-[260px_1fr]">
          <ol className="flex flex-col gap-4">
            {RUN_STEPS.map((label, i) => {
              const done = run.phase === 'done' || (run.phase === 'running' && i < run.step)
              const active = run.phase === 'running' && i === run.step
              return (
                <li key={label} className="flex items-center gap-3">
                  <span className={cn('flex h-7 w-7 items-center justify-center rounded-full border text-[12px]', done && 'border-brand bg-brand text-white', active && 'border-brand text-brand')}>
                    {done ? <Check className="h-4 w-4" /> : active ? <Loader2 className="h-4 w-4 animate-spin" /> : i + 1}
                  </span>
                  <span className={cn('text-[14px]', !done && !active && 'text-muted-foreground')}>{label}</span>
                </li>
              )
            })}
            {run.phase === 'running' && <p className="text-[12px] text-muted-foreground">{fmt(run.elapsed)} so far. Usually under a minute. Safe to leave; it lands in <Link href={`/${brandId}/history`} className="underline">History</Link>.</p>}
            {error && <ErrorBox code={error} />}
          </ol>
          <div className="flex justify-center rounded-xl bg-[hsl(var(--surface-sunken))] p-4">
            {run.phase === 'done'
              ? <VideoPlayer preset={preset} className={cn('rounded-lg', VIDEO_PRESETS[preset].vertical ? 'max-h-[520px]' : 'w-full')} />
              : <div className="flex aspect-video w-full items-center justify-center text-[13px] text-muted-foreground">{run.phase === 'failed' ? 'No video' : 'Your clip appears here'}</div>}
          </div>
        </div>
        <Button variant="secondary" className="self-start" onClick={() => setStepIx(0)}>Make another video</Button>
      </div>
    )
  }

  return (
    <div className="mx-auto flex max-w-[860px] flex-col gap-6">
      <div>
        <h1 className="text-[30px] font-semibold tracking-tight">Video studio</h1>
        <p className="mt-1 text-[14px] text-muted-foreground">Three steps to one short clip for {brandName}.</p>
      </div>
      {blocked && <NoVideoAccess scenario={scenario} brandId={brandId} />}
      <ol className="flex gap-2">
        {STEPS.map((s, i) => (
          <li key={s}>
            <button type="button" disabled={blocked} onClick={() => setStepIx(i)} className={cn('rounded-full px-3 py-1 text-[13px]', i === stepIx ? 'bg-slate-900 text-white' : 'bg-muted text-muted-foreground')}>
              {i + 1}. {s}
            </button>
          </li>
        ))}
      </ol>

      <fieldset disabled={blocked} className="disabled:opacity-60">
        {stepIx === 0 && (
          <div className="grid gap-4 md:grid-cols-2">
            {([['Vertical · 9:16', VERTICAL, Smartphone], ['Landscape · 16:9', LANDSCAPE, Monitor]] as const).map(([title, list, Icon]) => (
              <div key={title} className="rounded-xl border p-4">
                <div className="mb-3 flex items-center gap-2 text-[14px] font-medium"><Icon className="h-4 w-4" />{title}</div>
                <div className="flex flex-col gap-1">
                  {list.map((p) => (
                    <label key={p} className={cn('flex cursor-pointer items-center justify-between rounded-md px-3 py-2 text-[14px]', preset === p ? 'bg-brand-weak text-brand' : 'hover:bg-muted')}>
                      <span><input type="radio" className="mr-2" checked={preset === p} onChange={() => setPreset(p)} />{VIDEO_PRESETS[p].label}</span>
                      <span className="font-mono text-[11px] text-muted-foreground">{sizeOf(p)}</span>
                    </label>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
        {stepIx === 1 && (
          <div className="flex flex-col gap-4">
            <PromptInput value={prompt} onChange={setPrompt} />
            <div className="flex flex-col gap-2">
              <Eyebrow>Start from one of your images (optional)</Eyebrow>
              <StartImageStrip images={images} value={startId} onChange={setStartId} />
              {warn && <p className="text-[12px] text-amber-700">{warn}</p>}
            </div>
            <LogoModeSelector value={logoMode} onChange={setLogoMode} brandHasLogo={brandHasLogo} brandId={brandId} />
          </div>
        )}
        {stepIx === 2 && (
          <div className="flex flex-col gap-4">
            <Eyebrow>Length and cost</Eyebrow>
            <div className="grid grid-cols-3 gap-3">
              {LENGTHS.map((l) => (
                <button key={l} type="button" onClick={() => setLength(l)} className={cn('rounded-xl border p-4 text-left', length === l && 'border-brand ring-2 ring-brand/30')}>
                  <div className="text-[22px] font-semibold">{l}s</div>
                  <div className="text-[13px] text-muted-foreground">{costOf(l)} on your Gemini bill</div>
                </button>
              ))}
            </div>
            <p className="text-[13px] text-muted-foreground">{VIDEO_PRESETS[preset].label} · {sizeOf(preset)} · Logo: {logoMode} · {startId ? 'from your image' : 'from text'}</p>
          </div>
        )}
      </fieldset>

      <div className="flex justify-between">
        <Button variant="secondary" disabled={stepIx === 0 || blocked} onClick={() => setStepIx(stepIx - 1)}>Back</Button>
        {stepIx < 2
          ? <Button disabled={blocked} onClick={() => setStepIx(stepIx + 1)}>Next</Button>
          : <Button disabled={blocked} onClick={run.start}><Clapperboard className="h-4 w-4" />Make video · {costOf(length)}</Button>}
      </div>
    </div>
  )
}
