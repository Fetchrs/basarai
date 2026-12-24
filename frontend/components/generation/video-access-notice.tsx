'use client'

import { useState } from 'react'
import Link from 'next/link'
import { Notice } from '@/components/ui/notice'
import type { VideoBlock } from '@/lib/active-keys'

const LINK_CLASS = 'font-medium underline underline-offset-2'

interface VideoAccessNoticeProps {
  brandId: string
  block: VideoBlock
  onCheckAgain: () => Promise<void>
  onReloadKeys: () => Promise<void>
}

/** Why the video form is disabled, and what to do about it. */
export function VideoAccessNotice({
  brandId, block, onCheckAgain, onReloadKeys,
}: VideoAccessNoticeProps) {
  const [checking, setChecking] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function run(action: () => Promise<void>) {
    setChecking(true)
    setError(null)
    try {
      await action()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong. Please try again.')
    } finally {
      setChecking(false)
    }
  }

  if (block === 'keys_not_loaded') {
    return (
      <Notice variant="danger">
        Basar couldn&apos;t load this Brand&apos;s Provider Keys.{' '}
        <button
          type="button"
          onClick={() => run(onReloadKeys)}
          disabled={checking}
          className={`${LINK_CLASS} disabled:opacity-50`}
        >
          Try again
        </button>
      </Notice>
    )
  }

  if (block === 'no_key') {
    return (
      <Notice variant="warning">
        Videos need a Gemini key on a paid plan.{' '}
        <Link href={`/${brandId}/keys`} className={LINK_CLASS}>
          Add one
        </Link>{' '}
        on this Brand&apos;s Keys page.
      </Notice>
    )
  }

  return (
    <Notice variant="warning">
      This Brand&apos;s Gemini key can&apos;t make videos. Turn on billing for its project in{' '}
      <a
        href="https://aistudio.google.com/billing"
        target="_blank"
        rel="noreferrer"
        className={LINK_CLASS}
      >
        AI Studio
      </a>
      .{' '}
      <button
        type="button"
        onClick={() => run(onCheckAgain)}
        disabled={checking}
        className={`${LINK_CLASS} disabled:opacity-50`}
      >
        Check again
      </button>
      {error && <p className="mt-1.5 text-destructive">{error}</p>}
    </Notice>
  )
}
