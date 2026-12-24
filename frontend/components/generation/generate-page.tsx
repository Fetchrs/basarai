'use client'

import { useState } from 'react'
import { GeneratorForm } from '@/components/generation/generator-form'
import { VideoForm } from '@/components/generation/video-form'
import { SegmentedControl } from '@/components/ui/segmented-control'
import type { StartImage } from '@/lib/start-image'
import type { GenerationKind, VideoLengthChoice } from '@/types'

interface GeneratePageProps {
  brandId: string
  brandName: string
  brandHasLogo: boolean
  videoLengths: VideoLengthChoice[]
  /** Chosen on the image's page: opens on Video, to start from this image. */
  startImage: StartImage | null
}

export function GeneratePage({
  brandId, brandName, brandHasLogo, videoLengths, startImage,
}: GeneratePageProps) {
  const [kind, setKind] = useState<GenerationKind>(startImage ? 'video' : 'image')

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
        <VideoForm
          brandId={brandId}
          brandHasLogo={brandHasLogo}
          lengths={videoLengths}
          initialStartImage={startImage}
          shown={kind === 'video'}
        />
      </div>
    </div>
  )
}
