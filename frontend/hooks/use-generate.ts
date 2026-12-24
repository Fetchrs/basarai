'use client'

import { useEffect, useRef, useState } from 'react'
import { apiRequest, ApiError } from '@/lib/api'
import { pollIntervalMs, waitForGeneration } from '@/lib/generation-poll'
import type {
  GenerateRequest,
  GenerateVideoRequest,
  GenerationDetail,
  GenerationResponse,
} from '@/types'

export type GenerateState =
  | { status: 'idle' }
  | { status: 'submitting' }
  | { status: 'success'; result: GenerationResponse }
  | { status: 'error'; code: string; message: string }

/** What each route that starts a Generation takes. */
interface RequestBodies {
  generate: GenerateRequest
  'generate-video': GenerateVideoRequest
}

interface UseGenerateResult<Route extends keyof RequestBodies> {
  state: GenerateState
  generate: (body: RequestBodies[Route]) => Promise<void>
  reset: () => void
}

const FALLBACK_MESSAGE = 'Something went wrong. Please try again.'

export function useGenerate<Route extends keyof RequestBodies>(
  brandId: string,
  route: Route,
): UseGenerateResult<Route> {
  const [state, setState] = useState<GenerateState>({ status: 'idle' })
  // Bumped on every new start, reset and unmount, so a stale poll stops and stays quiet.
  const runRef = useRef(0)

  useEffect(() => () => {
    runRef.current += 1
  }, [])

  async function generate(body: RequestBodies[Route]) {
    const run = ++runRef.current
    const isCancelled = () => runRef.current !== run
    setState({ status: 'submitting' })
    try {
      const started = await apiRequest<GenerationResponse>(
        `/brands/${brandId}/${route}`,
        { method: 'POST', body: JSON.stringify(body) },
      )
      const finished = await waitForGeneration(
        () => apiRequest<GenerationDetail>(`/brands/${brandId}/generations/${started.id}`),
        { isCancelled, intervalMs: pollIntervalMs(started.kind) },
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
