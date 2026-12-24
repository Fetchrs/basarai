import { describe, expect, it, vi } from 'vitest'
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

  it('rides out a few failed reads', async () => {
    const read = reads(
      new Error('network'),
      new Error('network'),
      { id: 'g1', status: 'succeeded' },
    )

    expect(await waitForGeneration(read, { sleep: noWait })).toEqual({ id: 'g1', status: 'succeeded' })
  })

  it('gives up after repeated failed reads', async () => {
    const read = reads(new Error('one'), new Error('two'), new Error('three'))

    await expect(waitForGeneration(read, { sleep: noWait })).rejects.toThrow('three')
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

  it('stops at once on an error not worth retrying, such as a deleted Generation', async () => {
    const gone = new Error('Generation not found')
    const read = reads(gone)

    await expect(
      waitForGeneration(read, { sleep: noWait, isPermanent: (err) => err === gone }),
    ).rejects.toBe(gone)
    expect(read).toHaveBeenCalledTimes(1)
  })
})
