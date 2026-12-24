import type { BadgeProps } from '@/components/ui/badge'
import type { GenerationKind, GenerationStatus } from '@/types'

export const GENERATION_POLL_INTERVAL_MS = 2000
const VIDEO_POLL_INTERVAL_MS = 5000
const MAX_FAILED_READS_IN_A_ROW = 3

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
  /** Errors that retrying cannot fix, such as the Generation being deleted; rethrown at once. */
  isPermanent?: (err: unknown) => boolean
  sleep?: (ms: number) => Promise<void>
}

const sleepFor = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))

/**
 * Read a Generation every `intervalMs` until it is succeeded or failed, and return that read.
 * Returns null if cancelled first. A few failed reads in a row are ridden out; more rethrow,
 * as does a permanent error at once.
 */
export async function waitForGeneration<T extends { status: GenerationStatus }>(
  read: () => Promise<T>,
  {
    intervalMs = GENERATION_POLL_INTERVAL_MS,
    isCancelled = () => false,
    onRead,
    isPermanent = () => false,
    sleep = sleepFor,
  }: WaitOptions<T> = {},
): Promise<T | null> {
  let failedReads = 0
  while (!isCancelled()) {
    await sleep(intervalMs)
    if (isCancelled()) return null
    try {
      const row = await read()
      failedReads = 0
      if (isCancelled()) return null
      onRead?.(row)
      if (isGenerationFinal(row.status)) return row
    } catch (err) {
      failedReads += 1
      if (isPermanent(err) || failedReads >= MAX_FAILED_READS_IN_A_ROW) throw err
    }
  }
  return null
}
