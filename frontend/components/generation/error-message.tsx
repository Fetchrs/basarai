import Link from 'next/link'
import { Notice } from '@/components/ui/notice'
import { errorLink } from '@/lib/error-link'
import type { GenerationKind } from '@/types'

interface ErrorMessageProps {
  code: string
  message: string
  kind: GenerationKind
  brandId: string
}

/** Shown while Basar doesn't answer about a Generation it is making. */
export function UnreachableNotice({ kind }: { kind: GenerationKind }) {
  return (
    <Notice variant="warning">
      Basar can&apos;t be reached right now. Your {kind} may still be running. This page keeps
      trying.
    </Notice>
  )
}

export function ErrorMessage({ code, message, kind, brandId }: ErrorMessageProps) {
  const link = errorLink(code, kind, brandId)
  const external = link?.href.startsWith('https://')
  return (
    // At the in-progress limit nothing failed: the User only has to wait.
    <Notice variant={code === 'GENERATION_LIMIT_REACHED' ? 'warning' : 'danger'}>
      {message}{' '}
      {link && (
        <Link
          href={link.href}
          target={external ? '_blank' : undefined}
          rel={external ? 'noreferrer' : undefined}
          className="font-medium underline underline-offset-2"
        >
          {link.label}
        </Link>
      )}
    </Notice>
  )
}
