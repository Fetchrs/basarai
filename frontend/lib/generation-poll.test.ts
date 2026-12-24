import { describe, expect, it, vi } from 'vitest'
import { ApiError } from './api'
import { pollIntervalMs, waitForGeneration } from './generation-poll'
import type { GenerationStatus } from '@/types'

type Row = { id: string; status: GenerationStatus }

function reads(...outcomes: Array<Row | Error>) {
  const queue = [...outcomes]
  return vi.fn(async () => {
    const next = queue.shift()
    if (next === undefined) throw new Error('read more times than expected')
    if (next instanceof Error) throw next
    return next
  })
}

const noWait = async () => {}

describe('pollIntervalMs', () => {
  it('reads a running video every 5 seconds and an image every 2', () => {
    expect(pollIntervalMs('video')).toBe(5000)
    expect(pollIntervalMs('image')).toBe(2000)
  })
})

describe('waitForGeneration', () => {
  it('reads the Generation until it is final and returns that read', async () => {
    const read = reads(
      { id: 'g1', status: 'pending' },
      { id: 'g1', status: 'processing' },
      { id: 'g1', status: 'succeeded' },
    )

    const result = await waitForGeneration(read, { sleep: noWait })

    expect(result).toEqual({ id: 'g1', status: 'succeeded' })
    expect(read).toHaveBeenCalledTimes(3)
  })

  it('returns a failed Generation as final', async () => {
    const read = reads({ id: 'g1', status: 'failed' })

    expect(await waitForGeneration(read, { sleep: noWait })).toEqual({ id: 'g1', status: 'failed' })
  })

  it('waits between reads', async () => {
    const sleep = vi.fn(async () => {})
    const read = reads({ id: 'g1', status: 'processing' }, { id: 'g1', status: 'succeeded' })

    await waitForGeneration(read, { sleep, intervalMs: 1500 })

    expect(sleep).toHaveBeenCalledTimes(2)
    expect(sleep).toHaveBeenCalledWith(1500)
  })

  it('stops reading once cancelled', async () => {
    let cancelled = false
    const read = vi.fn(async (): Promise<Row> => {
      cancelled = true
      return { id: 'g1', status: 'processing' }
    })

    const result = await waitForGeneration(read, { sleep: noWait, isCancelled: () => cancelled })

    expect(result).toBeNull()
    expect(read).toHaveBeenCalledTimes(1)
  })

  it('keeps reading for as long as Basar cannot be reached, and says when that changes', async () => {
    const onReachable = vi.fn()
    const outage = Array.from({ length: 200 }, () => new TypeError('Failed to fetch'))
    const read = reads(
      { id: 'g1', status: 'processing' },
      ...outage,
      { id: 'g1', status: 'processing' },
      { id: 'g1', status: 'succeeded' },
    )

    const result = await waitForGeneration(read, { sleep: noWait, onReachable })

    expect(result).toEqual({ id: 'g1', status: 'succeeded' })
    expect(onReachable.mock.calls).toEqual([[false], [true]])
  })

  it.each([
    ['a server error', new ApiError('Internal Server Error', 'UNKNOWN')],
    ["a proxy's own 404", new ApiError('Not Found', 'UNKNOWN')],
    ['an expired session', new ApiError('Unauthorized', 'UNAUTHORIZED')],
  ])('does not take %s for the end of the Generation', async (_name, error) => {
    const read = reads(error, error, error, error, { id: 'g1', status: 'succeeded' })

    expect(await waitForGeneration(read, { sleep: noWait })).toEqual({ id: 'g1', status: 'succeeded' })
  })

  it('says nothing about a failed read once cancelled', async () => {
    let cancelled = false
    const onReachable = vi.fn()
    const read = vi.fn(async (): Promise<Row> => {
      cancelled = true
      throw new TypeError('Failed to fetch')
    })

    const result = await waitForGeneration(read, {
      sleep: noWait, onReachable, isCancelled: () => cancelled,
    })

    expect(result).toBeNull()
    expect(onReachable).not.toHaveBeenCalled()
  })

  it('reports every read, so a caller can show the Generation while it runs', async () => {
    const onRead = vi.fn()
    const read = reads(
      { id: 'g1', status: 'pending' },
      { id: 'g1', status: 'processing' },
      { id: 'g1', status: 'succeeded' },
    )

    await waitForGeneration(read, { sleep: noWait, onRead })

    expect(onRead.mock.calls.map(([row]) => row.status)).toEqual([
      'pending',
      'processing',
      'succeeded',
    ])
  })

  it.each(['GENERATION_NOT_FOUND', 'BRAND_NOT_FOUND'])(
    'stops at once when Basar answers %s',
    async (code) => {
      const gone = new ApiError('Not found', code)
      const read = reads(gone)

      await expect(waitForGeneration(read, { sleep: noWait })).rejects.toBe(gone)
      expect(read).toHaveBeenCalledTimes(1)
    },
  )
})
