import { describe, expect, it } from 'vitest'
import { PLATFORM_PRESETS, PRESET_FILTER_GROUPS } from './presets'

const options = PRESET_FILTER_GROUPS.flatMap((group) => group.options)

describe('the History Preset filter', () => {
  it('offers every image and video preset once', () => {
    expect(options.map((option) => option.value).sort()).toEqual(Object.keys(PLATFORM_PRESETS).sort())
  })

  it('tells the image and video Stories apart', () => {
    const labels = Object.fromEntries(options.map((option) => [option.value, option.label]))

    expect(labels.instagram_story).toBe('Instagram Story (image)')
    expect(labels.instagram_story_video).toBe('Instagram Story (video)')
    expect(labels.facebook_story).toBe('Facebook Story (image)')
    expect(labels.facebook_story_video).toBe('Facebook Story (video)')
    expect(labels.youtube_video).toBe('YouTube Video')
  })
})
