import { describe, expect, it } from 'vitest'
import { PLATFORM_PRESETS, PRESETS_BY_PLATFORM } from './presets'

describe('Platform Presets', () => {
  it('offers the 13 image presets, and no video presets, in the image form', () => {
    const offered = Object.values(PRESETS_BY_PLATFORM).flat()

    expect(offered).toHaveLength(13)
    expect(offered.filter((id) => PLATFORM_PRESETS[id].kind !== 'image')).toEqual([])
  })

  it('knows the 9 video presets by size', () => {
    const sizes = Object.entries(PLATFORM_PRESETS)
      .filter(([, preset]) => preset.kind === 'video')
      .map(([id, preset]) => [id, `${preset.width}x${preset.height}`])

    expect(Object.fromEntries(sizes)).toEqual({
      instagram_reel: '720x1280',
      instagram_story_video: '720x1280',
      tiktok_video: '720x1280',
      youtube_short: '720x1280',
      facebook_story_video: '720x1280',
      youtube_video: '1280x720',
      facebook_video: '1280x720',
      linkedin_video: '1280x720',
      x_video: '1280x720',
    })
  })
})
