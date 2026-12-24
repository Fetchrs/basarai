'use client'

import { useState } from 'react'
import Link from 'next/link'
import { Notice } from '@/components/ui/notice'

const LINK_CLASS = 'font-medium underline underline-offset-2'

interface VideoAccessNoticeProps {
  brandId: string
  /** False when the Brand has no Gemini key; true when its key can't make videos. */
  hasKey: boolean
  onCheckAgain: () => Promise<void>
}

/** Why the video form is disabled, and what to do about it. */
export function VideoAccessNotice({ brandId, hasKey, onCheckAgain }: VideoAccessNoticeProps) {
  const [checking, setChecking] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleCheckAgain() {
    setChecking(true)
    setError(null)
    try {
      await onCheckAgain()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong. Please try again.')
    } finally {
      setChecking(false)
    }
  }

  if (!hasKey) {
    return (
      <Notice variant="warning">
        Videos need a Gemini key on a paid plan.{' '}
        <Link href={`/${brandId}/keys`} className={LINK_CLASS}>
          Add one
        </Link>{' '}
        in this Brand&apos;s settings.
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
        onClick={handleCheckAgain}
        disabled={checking}
        className={`${LINK_CLASS} disabled:opacity-50`}
      >
        Check again
      </button>
      {error && <p className="mt-1.5 text-destructive">{error}</p>}
    </Notice>
  )
}
