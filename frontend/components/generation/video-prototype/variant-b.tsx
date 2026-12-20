'use client'
// PROTOTYPE (throwaway) Variant B: image-first. The Brand's images are the canvas; "Animate" on any
// image (or "From scratch") opens a side panel. Runs stack in a tray at the top.

import { useState } from 'react'
import { Clapperboard, Loader2, Plus, X } from 'lucide-react'
import { PromptInput } from '@/components/generation/prompt-input'
import { LogoModeSelector } from '@/components/generation/logo-mode-selector'
import { Button } from '@/components/ui/button'
import { Eyebrow } from '@/components/ui/eyebrow'
import { SegmentedControl } from '@/components/ui/segmented-control'
import type { LogoMode } from '@/types'
import {
  ErrorBox, LENGTHS, NoVideoAccess, VIDEO_PRESETS, VideoPlayer, costOf, fmt, scenarioError, sizeOf,
  useSimulatedRun, type Length, type Scenario, type VideoPreset,
} from './shared'
import { cropWarning, useBrandImages } from './start-image-picker'

interface Props { brandId: string; brandName: string; brandHasLogo: boolean; scenario: Scenario }

export function VariantB({ brandId, brandName, brandHasLogo, scenario }: Props) {
  const { images, loading } = useBrandImages(brandId)
  const [panelFor, setPanelFor] = useState<string | 'scratch' | null>(null)
  const [prompt, setPrompt] = useState('')
  const [preset, setPreset] = useState<VideoPreset>('instagram_reel')
  const [length, setLength] = useState<Length>(8)
  const [logoMode, setLogoMode] = useState<LogoMode>('none')
  const run = useSimulatedRun(scenario)
  const blocked = scenario === 'no_gemini' || scenario === 'free_key'
  const error = scenarioError(scenario)
  const start = images.find((i) => i.id === panelFor)
  const warn = cropWarning(start, VIDEO_PRESETS[preset].vertical)
  const showTray = run.phase !== 'idle'

  return (
    <div className="flex flex-col gap-5">
      <div>
        <h1 className="text-[30px] font-semibold leading-[1.16] tracking-tight">Bring {brandName} to life</h1>
        <p className="mt-1 text-[14px] text-muted-foreground">Pick one of your images to animate, or start a video from scratch.</p>
      </div>
      {blocked && <NoVideoAccess scenario={scenario} brandId={brandId} />}

      {showTray && (
        <div className="flex flex-col gap-2">
          <Eyebrow>Your videos</Eyebrow>
          <div className="flex items-start gap-3">
            <div className="w-[220px] overflow-hidden rounded-lg border bg-card">
              <div className="flex aspect-[9/16] max-h-[300px] w-full items-center justify-center bg-[hsl(var(--surface-sunken))]">
                {run.phase === 'done' && <VideoPlayer preset={preset} className="h-full w-full object-cover" />}
                {run.phase === 'running' && (
                  <div className="flex flex-col items-center gap-2 text-center">
                    <Loader2 className="h-5 w-5 animate-spin text-brand" />
                    <span className="text-[12px]">Making it · {fmt(run.elapsed)}</span>
                  </div>
                )}
                {run.phase === 'failed' && <span className="px-3 text-center text-[12px] text-destructive">Failed</span>}
              </div>
              <div className="p-2 font-mono text-[11px] text-muted-foreground">{VIDEO_PRESETS[preset].label} · {length}s · {costOf(length)}</div>
            </div>
            {error && <div className="max-w-[420px]"><ErrorBox code={error} /></div>}
          </div>
        </div>
      )}

      <div className="flex flex-col gap-2">
        <Eyebrow>Your images</Eyebrow>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <button
            type="button"
            disabled={blocked}
            onClick={() => setPanelFor('scratch')}
            className="flex aspect-square flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed text-[13px] text-muted-foreground disabled:opacity-50"
          >
            <Plus className="h-5 w-5" />From scratch
          </button>
          {loading && <p className="text-[12px] text-muted-foreground">Loading images…</p>}
          {images.map((img) => (
            <div key={img.id} className="group relative aspect-square overflow-hidden rounded-lg border">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={img.image_url!} alt={img.prompt_excerpt} className="h-full w-full object-cover" />
              <button
                type="button"
                disabled={blocked}
                onClick={() => setPanelFor(img.id)}
                className="absolute inset-x-2 bottom-2 flex items-center justify-center gap-1 rounded-md bg-slate-900/85 py-1.5 text-[12px] text-white opacity-0 transition group-hover:opacity-100 disabled:hidden"
              >
                <Clapperboard className="h-3.5 w-3.5" />Animate
              </button>
            </div>
          ))}
        </div>
      </div>

      {panelFor && (
        <aside className="fixed inset-y-0 right-0 z-40 flex w-[400px] flex-col gap-4 overflow-y-auto border-l bg-card p-5 shadow-2xl">
          <div className="flex items-center justify-between">
            <h2 className="text-[18px] font-semibold">{start ? 'Animate this image' : 'New video'}</h2>
            <button type="button" onClick={() => setPanelFor(null)} aria-label="Close"><X className="h-4 w-4" /></button>
          </div>
          {start && (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={start.image_url!} alt="" className="max-h-[180px] w-full rounded-md object-contain" />
          )}
          <PromptInput value={prompt} onChange={setPrompt} />
          <div className="flex flex-col gap-2">
            <Eyebrow>Platform</Eyebrow>
            <select value={preset} onChange={(e) => setPreset(e.target.value as VideoPreset)} className="rounded-md border px-2 py-2 text-[14px]">
              {(Object.keys(VIDEO_PRESETS) as VideoPreset[]).map((p) => (
                <option key={p} value={p}>{VIDEO_PRESETS[p].label} · {sizeOf(p)}</option>
              ))}
            </select>
            {warn && <p className="text-[12px] text-amber-700">{warn}</p>}
          </div>
          <div className="flex flex-col gap-2">
            <Eyebrow>Length</Eyebrow>
            <SegmentedControl
              aria-label="Length"
              value={String(length) as '4' | '8' | '12'}
              onChange={(v) => setLength(Number(v) as Length)}
              options={LENGTHS.map((l) => ({ value: String(l) as '4' | '8' | '12', label: `${l}s · ${costOf(l)}` }))}
            />
          </div>
          <LogoModeSelector value={logoMode} onChange={setLogoMode} brandHasLogo={brandHasLogo} brandId={brandId} />
          <Button size="lg" onClick={() => { run.start(); setPanelFor(null) }}>
            <Clapperboard className="h-4 w-4" />Make video · {costOf(length)} on your Gemini bill
          </Button>
        </aside>
      )}
    </div>
  )
}
