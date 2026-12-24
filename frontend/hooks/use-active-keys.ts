'use client'

import { useCallback, useEffect, useState } from 'react'
import { apiRequest } from '@/lib/api'
import { activeKeysOf, type ActiveKeys } from '@/lib/active-keys'
import type { ProviderKey } from '@/types'

const NO_KEYS = activeKeysOf([])

interface UseActiveKeysResult {
  activeKeys: ActiveKeys
  loading: boolean
  /** Why the last read failed; stays while the keys are read again. */
  error: string | null
  refetch: () => Promise<void>
}

export function useActiveKeys(brandId: string): UseActiveKeysResult {
  const [activeKeys, setActiveKeys] = useState<ActiveKeys>(NO_KEYS)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const keys = await apiRequest<ProviderKey[]>(`/brands/${brandId}/keys`)
      setActiveKeys(activeKeysOf(keys))
      setError(null)
    } catch (err) {
      setActiveKeys(NO_KEYS)
      setError(err instanceof Error ? err.message : 'Failed to load keys')
    } finally {
      setLoading(false)
    }
  }, [brandId])

  useEffect(() => {
    load()
  }, [load])

  return { activeKeys, loading, error, refetch: load }
}
