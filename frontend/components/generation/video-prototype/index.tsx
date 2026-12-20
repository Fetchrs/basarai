'use client'
// PROTOTYPE (throwaway): three video-making layouts on the Brand page, switched with ?variant=A|B|C
// and ?state=<scenario>. Lives on branch prototype/video-generate-ui only; never merge.

import { useSearchParams } from 'next/navigation'
import { PrototypeSwitcher } from './prototype-switcher'
import { SCENARIOS, type Scenario } from './shared'
import { VariantA } from './variant-a'
import { VariantB } from './variant-b'
import { VariantC } from './variant-c'

const NAMES = { A: 'Image | Video switch', B: 'Animate your images', C: 'Video studio steps' }

export function VideoPrototype(props: { brandId: string; brandName: string; brandHasLogo: boolean }) {
  const params = useSearchParams()
  const variant = (params.get('variant') ?? 'A').toUpperCase()
  const raw = params.get('state') ?? 'ready'
  const scenario = (SCENARIOS as string[]).includes(raw) ? (raw as Scenario) : 'ready'
  const shared = { ...props, scenario }
  return (
    <>
      {variant === 'A' && <VariantA key={scenario} {...shared} />}
      {variant === 'B' && <VariantB key={scenario} {...shared} />}
      {variant === 'C' && <VariantC key={scenario} {...shared} />}
      <PrototypeSwitcher variants={['A', 'B', 'C']} names={NAMES} current={variant} scenario={scenario} />
    </>
  )
}
