'use client'

import { useEffect, useRef, useState } from 'react'
import { apiRequest, ApiError } from '@/lib/api'
import { waitForGeneration } from '@/lib/generation-poll'
import type { GenerateRequest, GenerationDetail, GenerationResponse } from '@/types'

export type GenerateState =
  | { status: 'idle' }
  | { status: 'submitting' }
  | { status: 'success'; result: GenerationResponse }
  | { status: 'error'; code: string; message: string }

interface UseGenerateResult {
  state: GenerateState
  generate: (body: GenerateRequest) => Promise<void>
  reset: () => void
}

const FALLBACK_MESSAGE = 'Something went wrong. Please try again.'

export function useGenerate(brandId: string): UseGenerateResult {
  const [state, setState] = useState<GenerateState>({ status: 'idle' })
  // Bumped on every new start, reset and unmount, so a stale poll stops and stays quiet.
  const runRef = useRef(0)

  useEffect(() => () => {
    runRef.current += 1
  }, [])

  async function generate(body: GenerateRequest) {
    const run = ++runRef.current
    const isCancelled = () => runRef.current !== run
    setState({ status: 'submitting' })
    try {
      const started = await apiRequest<GenerationResponse>(
        `/brands/${brandId}/generate`,
        { method: 'POST', body: JSON.stringify(body) },
      )
      const finished = await waitForGeneration(
        () => apiRequest<GenerationDetail>(`/brands/${brandId}/generations/${started.id}`),
        { isCancelled },
      )
      if (finished === null) return
      if (finished.status === 'failed') {
        setState({
          status: 'error',
          code: finished.error_code ?? 'UNKNOWN',
          message: finished.error_message ?? FALLBACK_MESSAGE,
        })
      } else {
        setState({ status: 'success', result: finished })
      }
    } catch (err) {
      if (isCancelled()) return
      const code = err instanceof ApiError ? err.code : 'UNKNOWN'
      const message = err instanceof Error ? err.message : FALLBACK_MESSAGE
      setState({ status: 'error', code, message })
    }
  }

  function reset() {
    runRef.current += 1
    setState({ status: 'idle' })
  }

  return { state, generate, reset }
}
