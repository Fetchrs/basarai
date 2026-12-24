'use client'

import { useCallback, useMemo } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import { useGenerationHistory } from '@/hooks/use-generation-history'
import { useDeleteGeneration } from '@/hooks/use-delete-generation'
import { useBrand } from '@/hooks/use-brand'
import { HistoryList } from '@/components/history/history-list'
import { HistoryFilters } from '@/components/history/history-filters'
import { KindTabs } from '@/components/history/kind-tabs'
import { historySearch, kindFilter, type HistoryFilters as Filters } from '@/lib/history'
import type { GenerationHistoryItem } from '@/types'

interface HistoryPageProps {
  params: { brandId: string }
}

export default function HistoryPage({ params }: HistoryPageProps) {
  const { brandId } = params
  const router = useRouter()
  const searchParams = useSearchParams()
  const { brand } = useBrand(brandId)

  const provider = searchParams.get('provider') ?? undefined
  const status = searchParams.get('status') ?? undefined
  const preset = searchParams.get('preset') ?? undefined
  const kind = kindFilter(searchParams.get('kind'))
  const cursor = searchParams.get('cursor') ?? undefined
  const filters = useMemo(
    () => ({ provider, status, preset, kind }),
    [provider, status, preset, kind],
  )

  const {
    items, counts, loading, loadingMore, error, hasNext, activeCursor, loadMore, removeItem,
  } = useGenerationHistory(brandId, filters, cursor)
  const { deleteGeneration } = useDeleteGeneration(brandId)

  const pathWith = (changes: Filters) =>
    `/${brandId}/history${historySearch({ ...filters, ...changes })}`

  const handleLoadMore = useCallback(async () => {
    const loadedCursor = await loadMore()
    if (!loadedCursor) return
    window.history.replaceState(
      null, '', `/${brandId}/history${historySearch(filters, loadedCursor)}`,
    )
  }, [brandId, loadMore, filters])

  const handleDelete = useCallback(
    async (item: GenerationHistoryItem) => {
      const outcome = await deleteGeneration(item.id)
      if (outcome.ok) removeItem(item)
      return outcome
    },
    [deleteGeneration, removeItem],
  )

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-[30px] font-semibold leading-[1.16] tracking-tight">History</h1>
          <p className="mt-1 text-[14px] text-muted-foreground">{brand?.name ?? 'Brand'}</p>
        </div>
        <HistoryFilters
          provider={provider}
          status={status}
          preset={preset}
          onProviderChange={(value) => router.push(pathWith({ provider: value }))}
          onStatusChange={(value) => router.push(pathWith({ status: value }))}
          onPresetChange={(value) => router.push(pathWith({ preset: value }))}
        />
      </div>
      <KindTabs kind={kind} counts={counts} hrefFor={(value) => pathWith({ kind: value })} />
      <HistoryList
        items={items}
        loading={loading}
        loadingMore={loadingMore}
        error={error}
        hasNext={hasNext}
        onLoadMore={handleLoadMore}
        brandId={brandId}
        search={historySearch(filters, activeCursor)}
        kind={kind}
        filtered={Boolean(provider || status || preset)}
        onDelete={handleDelete}
      />
    </div>
  )
}
