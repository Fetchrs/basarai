import { describe, expect, it } from 'vitest'
import { cropWarning } from './start-image'

const REEL = { width: 720, height: 1280 }
const YOUTUBE = { width: 1280, height: 720 }

describe('the crop warning of a Start Image', () => {
  it.each([
    ['a square image in a vertical video', { width: 1080, height: 1080 }, REEL,
      "This image isn't 9:16, so its left and right edges will be cut."],
    ['a square image in a landscape video', { width: 1080, height: 1080 }, YOUTUBE,
      "This image isn't 16:9, so its top and bottom will be cut."],
    ['a vertical image in a landscape video', { width: 1080, height: 1920 }, YOUTUBE,
      "This image isn't 16:9, so its top and bottom will be cut."],
    ['a banner in a landscape video', { width: 1584, height: 396 }, YOUTUBE,
      "This image isn't 16:9, so its left and right edges will be cut."],
    ['a link image in a landscape video', { width: 1200, height: 630 }, YOUTUBE,
      "This image isn't 16:9, so its left and right edges will be cut."],
  ])('says which edges %s loses', (_name, image, video, text) => {
    expect(cropWarning(image, video)).toBe(text)
  })

  it.each([
    ['vertical', { width: 1080, height: 1920 }, REEL],
    ['landscape', { width: 1200, height: 675 }, YOUTUBE],
  ])('is absent when both are %s', (_name, image, video) => {
    expect(cropWarning(image, video)).toBeNull()
  })
})
