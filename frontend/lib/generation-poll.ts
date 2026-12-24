import type { BadgeProps } from '@/components/ui/badge'
import { ApiError } from './api'
import type { GenerationKind, GenerationStatus } from '@/types'

export const GENERATION_POLL_INTERVAL_MS = 2000
const VIDEO_POLL_INTERVAL_MS = 5000

/** Videos take from under a minute to a few, so they are read less often. */
export function pollIntervalMs(kind: GenerationKind): number {
  return kind === 'video' ? VIDEO_POLL_INTERVAL_MS : GENERATION_POLL_INTERVAL_MS
}

export function isGenerationFinal(status: GenerationStatus): boolean {
  return status === 'succeeded' || status === 'failed'
}

export const STATUS_BADGE_VARIANT: Record<GenerationStatus, BadgeProps['variant']> = {
  pending: 'warning',
  processing: 'warning',
  succeeded: 'success',
  failed: 'danger',
}

interface WaitOptions<T> {
  intervalMs?: number
  isCancelled?: () => boolean
  /** Called with every successful read, the final one included. */
  onRead?: (row: T) => void
  /** Called when reads start to fail (false), and when they work again (true). */
  onReachable?: (reachable: boolean) => void
  sleep?: (ms: number) => Promise<void>
}

const sleepFor = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))

/** Whether Basar answered that the Generation was deleted, itself or with its Brand. */
export function isGone(err: unknown): boolean {
  return (
    err instanceof ApiError &&
    (err.code === 'GENERATION_NOT_FOUND' || err.code === 'BRAND_NOT_FOUND')
  )
}

/**
 * Read a Generation every `intervalMs` until it is succeeded or failed, and return that read.
 * Returns null if cancelled first, and rethrows when the Generation is gone. Any other failed
 * read says nothing about a Generation the User may be paying for, so reading goes on.
 */
export async function waitForGeneration<T extends { status: GenerationStatus }>(
  read: () => Promise<T>,
  {
    intervalMs = GENERATION_POLL_INTERVAL_MS,
    isCancelled = () => false,
    onRead,
    onReachable,
    sleep = sleepFor,
  }: WaitOptions<T> = {},
): Promise<T | null> {
  let reachable = true
  const noteReachable = (now: boolean) => {
    if (now !== reachable) onReachable?.(now)
    reachable = now
  }
  while (!isCancelled()) {
    await sleep(intervalMs)
    if (isCancelled()) return null
    try {
      const row = await read()
      if (isCancelled()) return null
      noteReachable(true)
      onRead?.(row)
      if (isGenerationFinal(row.status)) return row
    } catch (err) {
      if (isCancelled()) return null
      if (isGone(err)) throw err
      noteReachable(false)
    }
  }
  return null
}
