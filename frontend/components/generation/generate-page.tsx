'use client'

import { useState } from 'react'
import { GeneratorForm } from '@/components/generation/generator-form'
import { VideoForm } from '@/components/generation/video-form'
import { SegmentedControl } from '@/components/ui/segmented-control'
import type { GenerationKind } from '@/types'

interface GeneratePageProps {
  brandId: string
  brandName: string
  brandHasLogo: boolean
}

export function GeneratePage({ brandId, brandName, brandHasLogo }: GeneratePageProps) {
  const [kind, setKind] = useState<GenerationKind>('image')

  return (
    <div className="flex flex-col gap-4">
      <SegmentedControl
        aria-label="Make"
        className="self-start"
        value={kind}
        onChange={setKind}
        options={[
          { value: 'image', label: 'Image' },
          { value: 'video', label: 'Video' },
        ]}
      />
      {/* Both stay mounted, so switching keeps a typed prompt and a running Generation. */}
      <div hidden={kind !== 'image'}>
        <GeneratorForm brandId={brandId} brandName={brandName} brandHasLogo={brandHasLogo} />
      </div>
      <div hidden={kind !== 'video'}>
        <VideoForm brandId={brandId} brandHasLogo={brandHasLogo} />
      </div>
    </div>
  )
}
