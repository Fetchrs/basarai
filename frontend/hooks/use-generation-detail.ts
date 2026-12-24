'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { apiRequest } from '@/lib/api'
import {
  isGenerationFinal, isGone, pollIntervalMs, waitForGeneration,
} from '@/lib/generation-poll'
import type { GenerationDetail } from '@/types'

interface UseGenerationDetailResult {
  detail: GenerationDetail | null
  loading: boolean
  error: string | null
  notFound: boolean
  /** Whether a running Generation can't be read now; `detail` is then the last read. */
  unreachable: boolean
}

export function useGenerationDetail(brandId: string, generationId: string): UseGenerationDetailResult {
  const [detail, setDetail] = useState<GenerationDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notFound, setNotFound] = useState(false)
  const [unreachable, setUnreachable] = useState(false)
  const requestSeqRef = useRef(0)

  const readDetail = useCallback(
    () => apiRequest<GenerationDetail>(`/brands/${brandId}/generations/${generationId}`),
    [brandId, generationId],
  )

  const showFailure = useCallback((err: unknown) => {
    setDetail(null)
    if (isGone(err)) {
      setNotFound(true)
    } else {
      setError(err instanceof Error ? err.message : 'Failed to load generation')
    }
  }, [])

  useEffect(() => {
    const requestSeq = ++requestSeqRef.current
    setLoading(true)
    setError(null)
    setNotFound(false)
    readDetail()
      .then((data) => {
        if (requestSeq === requestSeqRef.current) setDetail(data)
      })
      .catch((err) => {
        if (requestSeq === requestSeqRef.current) showFailure(err)
      })
      .finally(() => {
        if (requestSeq === requestSeqRef.current) setLoading(false)
      })
  }, [readDetail, showFailure])

  // A running Generation is re-read until it is final, without flashing the loading
  // state. Reading goes on while Basar can't be reached, and stops if it was deleted.
  const runningKind = detail !== null && !isGenerationFinal(detail.status) ? detail.kind : null
  useEffect(() => {
    if (runningKind === null) return
    let cancelled = false
    const isCancelled = () => cancelled
    waitForGeneration(readDetail, {
      intervalMs: pollIntervalMs(runningKind),
      isCancelled,
      onRead: setDetail,
      onReachable: (reachable) => setUnreachable(!reachable),
    })
      .catch((err) => {
        if (!cancelled) showFailure(err)
      })
    return () => {
      cancelled = true
      setUnreachable(false)
    }
  }, [runningKind, readDetail, showFailure])

  return { detail, loading, error, notFound, unreachable }
}
