import type { GenerationHistoryItem } from '@/types'
import { aspectRatioLabel } from './presets'

/** What the video form needs to know about an image to start a video from it. */
export type StartImage = Pick<
  GenerationHistoryItem,
  'id' | 'image_url' | 'width' | 'height' | 'prompt_excerpt'
>

type Size = Pick<StartImage, 'width' | 'height'>

/** Which edges Google cuts to fit the image to the video, or null when it fits as it is. */
export function cropWarning(image: Size, video: Size): string | null {
  const imageRatio = image.width / image.height
  const videoRatio = video.width / video.height
  if (imageRatio === videoRatio) return null
  const cut = imageRatio > videoRatio ? 'left and right edges' : 'top and bottom'
  return `This image isn't ${aspectRatioLabel(video.width, video.height)}, so its ${cut} will be cut.`
}

/** The Generate page in Video mode, with this image chosen as the Start Image. */
export function makeVideoHref(brandId: string, imageId: string): string {
  return `/${brandId}?start_image=${imageId}`
}
