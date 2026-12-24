'use client'

import { useEffect, useRef } from 'react'
import { useReducedMotion } from '@/hooks/use-reduced-motion'

interface GalleryVideoProps {
  src: string
  poster: string | null
}

/** A video that plays muted and looping while on screen, or only its first frame with reduced motion. */
export function GalleryVideo({ src, poster }: GalleryVideoProps) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const reducedMotion = useReducedMotion()

  useEffect(() => {
    const video = videoRef.current
    if (!video || reducedMotion) return
    const observer = new IntersectionObserver(([entry]) => {
      // play() rejects when a pause or a missing file cuts it short; the poster stays.
      if (entry.isIntersecting) video.play().catch(() => {})
      else video.pause()
    })
    observer.observe(video)
    return () => observer.disconnect()
  }, [reducedMotion])

  if (reducedMotion && poster) {
    // eslint-disable-next-line @next/next/no-img-element
    return <img src={poster} alt="" className="h-full w-full object-cover" />
  }

  return (
    <video
      ref={videoRef}
      src={src}
      poster={poster ?? undefined}
      className="h-full w-full object-cover"
      preload="none"
      muted
      loop
      playsInline
    />
  )
}
