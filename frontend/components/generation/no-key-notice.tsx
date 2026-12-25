import Link from 'next/link'
import type { Provider } from '@/types'
import { PROVIDER_LABELS } from '@/lib/providers'
import { Notice } from '@/components/ui/notice'

interface NoKeyNoticeProps {
  provider: Provider
  brandId: string
}

export function NoKeyNotice({ provider, brandId }: NoKeyNoticeProps) {
  return (
    <Notice variant="warning">
      No {PROVIDER_LABELS[provider]} key yet —{' '}
      <Link
        href={`/${brandId}/keys`}
        className="font-medium underline underline-offset-2"
      >
        Add one
      </Link>{' '}
      to generate with this provider.
    </Notice>
  )
}
