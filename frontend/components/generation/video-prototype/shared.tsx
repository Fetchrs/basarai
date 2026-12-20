'use client'
// PROTOTYPE (throwaway): video Generation UI for "How does making a video look in the web app?"
// Nothing here calls the backend to make a video. Runs are simulated in memory.

import { useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import { Notice } from '@/components/ui/notice'

export type VideoPreset =
  | 'instagram_reel' | 'instagram_story_video' | 'tiktok_video' | 'youtube_short' | 'facebook_story_video'
  | 'youtube_video' | 'facebook_video' | 'linkedin_video' | 'x_video'

export interface VideoPresetInfo { label: string; platform: string; vertical: boolean }

export const VIDEO_PRESETS: Record<VideoPreset, VideoPresetInfo> = {
  instagram_reel:        { label: 'Instagram Reel',  platform: 'Instagram', vertical: true },
  instagram_story_video: { label: 'Instagram Story', platform: 'Instagram', vertical: true },
  tiktok_video:          { label: 'TikTok Video',    platform: 'TikTok',    vertical: true },
  youtube_short:         { label: 'YouTube Short',   platform: 'YouTube',   vertical: true },
  facebook_story_video:  { label: 'Facebook Story',  platform: 'Facebook',  vertical: true },
  youtube_video:         { label: 'YouTube Video',   platform: 'YouTube',   vertical: false },
  facebook_video:        { label: 'Facebook Video',  platform: 'Facebook',  vertical: false },
  linkedin_video:        { label: 'LinkedIn Video',  platform: 'LinkedIn',  vertical: false },
  x_video:               { label: 'X Video',         platform: 'X',         vertical: false },
}

export const VERTICAL = (Object.keys(VIDEO_PRESETS) as VideoPreset[]).filter((p) => VIDEO_PRESETS[p].vertical)
export const LANDSCAPE = (Object.keys(VIDEO_PRESETS) as VideoPreset[]).filter((p) => !VIDEO_PRESETS[p].vertical)

export type Length = 4 | 8 | 12
export const LENGTHS: Length[] = [4, 8, 12]
const PRICE_PER_SECOND = 0.0695
export const costOf = (s: Length) => `≈ $${(PRICE_PER_SECOND * s).toFixed(2)}`

export const sizeOf = (p: VideoPreset) => (VIDEO_PRESETS[p].vertical ? '720 × 1280' : '1280 × 720')
export const clipFor = (p: VideoPreset) =>
  VIDEO_PRESETS[p].vertical ? '/prototype-video/vertical.mp4' : '/prototype-video/landscape.mp4'

// Scenario the prototype is showing. Picked from the floating bar (?state=).
export type Scenario = 'ready' | 'no_gemini' | 'free_key' | 'running' | 'done' | `failed_${ErrorCode}`
export type ErrorCode =
  | 'CONTENT_POLICY' | 'VIDEO_NOT_AVAILABLE' | 'RATE_LIMITED' | 'TIMEOUT' | 'INTERRUPTED' | 'STORAGE_FAILED' | 'MODEL_RETIRED'
export const ERROR_CODES: ErrorCode[] = [
  'CONTENT_POLICY', 'VIDEO_NOT_AVAILABLE', 'RATE_LIMITED', 'TIMEOUT', 'INTERRUPTED', 'STORAGE_FAILED', 'MODEL_RETIRED',
]
export const SCENARIOS: Scenario[] = ['ready', 'no_gemini', 'free_key', 'running', 'done', ...ERROR_CODES.map((c) => `failed_${c}` as Scenario)]

// Draft wording for each video error, for the User to judge.
export const ERROR_COPY: Record<ErrorCode, { title: string; body: string; action?: string }> = {
  CONTENT_POLICY: { title: 'Google blocked this prompt', body: "Videos can't show real people's names or likenesses. Remove the reference and try again. You weren't charged." },
  VIDEO_NOT_AVAILABLE: { title: "This Gemini key can't make videos", body: 'Free-plan keys have no video access. Turn on billing for its project in AI Studio.', action: 'Open AI Studio billing' },
  RATE_LIMITED: { title: 'Google stopped this', body: 'Your key hit its spending or usage limit. Try again later, or raise the limit in AI Studio.', action: 'Open AI Studio limits' },
  TIMEOUT: { title: 'This video took too long', body: 'Google didn’t finish it within 10 minutes, so Basar cancelled it. Try again.' },
  INTERRUPTED: { title: 'This video was interrupted', body: 'Basar restarted before Google accepted it. Try again.' },
  STORAGE_FAILED: { title: 'Basar couldn’t save this video', body: 'Google made it, but copying it into Basar failed 3 times. Try again.' },
  MODEL_RETIRED: { title: 'Video is temporarily unavailable', body: 'Google retired the video model Basar uses. We’re moving to the new one.' },
}

export function scenarioError(s: Scenario): ErrorCode | null {
  return s.startsWith('failed_') ? (s.slice(7) as ErrorCode) : null
}

export function NoVideoAccess({ scenario, brandId }: { scenario: Scenario; brandId: string }) {
  if (scenario === 'no_gemini')
    return (
      <Notice variant="warning">
        Videos need a Gemini key on a paid plan.{' '}
        <Link href={`/${brandId}/keys`} className="font-medium underline underline-offset-2">Add one</Link> in this
        Brand&apos;s settings.
      </Notice>
    )
  if (scenario === 'free_key')
    return (
      <Notice variant="warning">
        This Brand&apos;s Gemini key can&apos;t make videos. Turn on billing for its project in AI Studio.{' '}
        <button type="button" className="font-medium underline underline-offset-2">Check again</button>
      </Notice>
    )
  return null
}

export function ErrorBox({ code }: { code: ErrorCode }) {
  const e = ERROR_COPY[code]
  return (
    <Notice variant="warning">
      <span className="font-medium">{e.title}.</span> {e.body}{' '}
      {e.action && <a href="https://aistudio.google.com" target="_blank" rel="noreferrer" className="underline underline-offset-2">{e.action}</a>}
    </Notice>
  )
}

// Simulated run: Google takes ~25s for 8s at 720p; compressed 4× here.
export const RUN_STEPS = ['Sent to Google', 'Making the clip', 'Saving to Basar', 'Ready'] as const

export function useSimulatedRun(scenario: Scenario) {
  const [phase, setPhase] = useState<'idle' | 'running' | 'done' | 'failed'>('idle')
  const [elapsed, setElapsed] = useState(0)
  const timer = useRef<ReturnType<typeof setInterval> | null>(null)

  useEffect(() => {
    if (timer.current) clearInterval(timer.current)
    setElapsed(0)
    if (scenario === 'running') start()
    else setPhase(scenario === 'done' ? 'done' : scenarioError(scenario) ? 'failed' : 'idle')
    return () => { if (timer.current) clearInterval(timer.current) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scenario])

  function start() {
    setPhase('running')
    setElapsed(0)
    if (timer.current) clearInterval(timer.current)
    timer.current = setInterval(() => {
      setElapsed((e) => {
        const next = e + 4
        if (next >= 32 && scenario !== 'running') {
          if (timer.current) clearInterval(timer.current)
          setPhase('done')
        }
        return next
      })
    }, 1000)
  }

  const step = elapsed < 4 ? 0 : elapsed < 24 ? 1 : elapsed < 32 ? 2 : 3
  return { phase, elapsed, step, start }
}

export const fmt = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`

export function VideoPlayer({ preset, className }: { preset: VideoPreset; className?: string }) {
  return (
    // eslint-disable-next-line jsx-a11y/media-has-caption
    <video src={clipFor(preset)} controls autoPlay muted loop playsInline className={className} />
  )
}
