import Link from 'next/link'
import { cn } from '@/lib/utils'
import type { GenerationKind } from '@/types'

const TABS: { kind: GenerationKind | undefined; label: string }[] = [
  { kind: undefined, label: 'Everything' },
  { kind: 'image', label: 'Images' },
  { kind: 'video', label: 'Videos' },
]

interface KindTabsProps {
  kind: GenerationKind | undefined
  counts: Record<GenerationKind, number> | null
  hrefFor: (kind: GenerationKind | undefined) => string
}

export function KindTabs({ kind, counts, hrefFor }: KindTabsProps) {
  return (
    <nav aria-label="Kind" className="flex gap-5 border-b text-[14px]">
      {TABS.map((tab) => (
        <Link
          key={tab.label}
          href={hrefFor(tab.kind)}
          scroll={false}
          aria-current={tab.kind === kind ? 'page' : undefined}
          className={cn(
            '-mb-px border-b-2 pb-2 no-underline',
            tab.kind === kind
              ? 'border-brand font-medium text-foreground'
              : 'border-transparent text-muted-foreground hover:text-foreground',
          )}
        >
          {tab.label}{' '}
          {counts && (
            <span className="ml-0.5 font-mono text-[12px]">
              {tab.kind ? counts[tab.kind] : counts.image + counts.video}
            </span>
          )}
        </Link>
      ))}
    </nav>
  )
}
