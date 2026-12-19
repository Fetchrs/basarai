import type { GenerationStatus } from '@/types'

export const GENERATION_POLL_INTERVAL_MS = 2000
const MAX_FAILED_READS_IN_A_ROW = 3

export function isGenerationFinal(status: GenerationStatus): boolean {
  return status === 'succeeded' || status === 'failed'
}

interface WaitOptions {
  intervalMs?: number
  isCancelled?: () => boolean
  sleep?: (ms: number) => Promise<void>
}

const sleepFor = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))

/**
 * Read a Generation every `intervalMs` until it is succeeded or failed, and return that read.
 * Returns null if cancelled first. A few failed reads in a row are ridden out; more rethrow.
 */
export async function waitForGeneration<T extends { status: GenerationStatus }>(
  read: () => Promise<T>,
  {
    intervalMs = GENERATION_POLL_INTERVAL_MS,
    isCancelled = () => false,
    sleep = sleepFor,
  }: WaitOptions = {},
): Promise<T | null> {
  let failedReads = 0
  while (!isCancelled()) {
    await sleep(intervalMs)
    if (isCancelled()) return null
    try {
      const row = await read()
      failedReads = 0
      if (isGenerationFinal(row.status)) return isCancelled() ? null : row
    } catch (err) {
      failedReads += 1
      if (failedReads >= MAX_FAILED_READS_IN_A_ROW) throw err
    }
  }
  return null
}
