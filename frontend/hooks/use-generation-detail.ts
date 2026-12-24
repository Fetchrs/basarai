'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { apiRequest, ApiError } from '@/lib/api'
import { isGenerationFinal, pollIntervalMs, waitForGeneration } from '@/lib/generation-poll'
import type { GenerationDetail } from '@/types'

interface UseGenerationDetailResult {
  detail: GenerationDetail | null
  loading: boolean
  error: string | null
  notFound: boolean
}

const isNotFound = (err: unknown) => err instanceof ApiError && err.code === 'GENERATION_NOT_FOUND'

export function useGenerationDetail(brandId: string, generationId: string): UseGenerationDetailResult {
  const [detail, setDetail] = useState<GenerationDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notFound, setNotFound] = useState(false)
  const requestSeqRef = useRef(0)

  const readDetail = useCallback(
    () => apiRequest<GenerationDetail>(`/brands/${brandId}/generations/${generationId}`),
    [brandId, generationId],
  )

  const showFailure = useCallback((err: unknown) => {
    setDetail(null)
    if (isNotFound(err)) {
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
  // state. Reading stops at once if it was deleted, and after a few failed reads in a row.
  const runningKind = detail !== null && !isGenerationFinal(detail.status) ? detail.kind : null
  useEffect(() => {
    if (runningKind === null) return
    let cancelled = false
    const isCancelled = () => cancelled
    waitForGeneration(readDetail, {
      intervalMs: pollIntervalMs(runningKind),
      isCancelled,
      onRead: setDetail,
      isPermanent: isNotFound,
    })
      .catch((err) => {
        if (!cancelled) showFailure(err)
      })
    return () => {
      cancelled = true
    }
  }, [runningKind, readDetail, showFailure])

  return { detail, loading, error, notFound }
}
