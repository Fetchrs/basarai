import type { Browser } from '@e2e-dev/web'
import { expect, type App, type Screen } from 'e2e'
import { SIGNED_IN, createBrand, test, uniqueName } from './fixtures'

type Page = { app: App; browser: Browser; screen: Screen }

test.describe('Generations', { session: SIGNED_IN }, () => {
  /** A new Brand with a Gemini key. Returns the address of its page, where Generations are made. */
  async function brandWithGeminiKey({ app, browser, screen }: Page, geminiKey: string) {
    await createBrand({ app, screen }, uniqueName('Nile Coffee'))
    const brandPath = new URL(await browser.url()).pathname

    await app.open(`${brandPath}/keys`)
    await screen.getByRole('button', 'Add key').tap()
    const dialog = screen.getByRole('dialog')
    await dialog.getByRole('radio', 'Gemini').tap()
    await dialog.getByLabel('API key').fill(geminiKey)
    await dialog.getByRole('button', 'Add key').tap()
    await screen.getByRole('radio', 'Gemini (1)').waitFor()

    await app.open(brandPath)
    return brandPath
  }

  async function makeImage(screen: Screen, prompt: string) {
    await screen.getByPlaceholder('Describe the image…').fill(prompt)
    await screen.getByRole('button', 'Generate').tap()
    await screen.getByRole('img', prompt).waitFor({ timeout: 60_000 })
  }

  async function makeVideo(screen: Screen, prompt: string) {
    await screen.getByRole('radio', 'Video').tap()
    await screen.getByPlaceholder('Describe the video…').fill(prompt)
    await screen.getByRole('button', /^Make video/).tap()
    await screen.getByLabel(prompt).waitFor({ timeout: 90_000 })
  }

  /** The size of a picture or video once the browser has loaded it; a broken one stays 0 × 0. */
  const loadedSize = (browser: Browser, selector: string) =>
    browser.evaluate((css) => {
      const media = document.querySelector(css)
      if (media instanceof HTMLImageElement) return `${media.naturalWidth} × ${media.naturalHeight}`
      if (media instanceof HTMLVideoElement) return `${media.videoWidth} × ${media.videoHeight}`
      return 'not on the page'
    }, selector)

  test('a User makes an image', async ({ app, browser, screen, services }) => {
    const prompt = uniqueName('A red kettle on a blue table')
    await brandWithGeminiKey({ app, browser, screen }, services.basar.geminiKey)

    await makeImage(screen, prompt)

    await expect.poll(() => loadedSize(browser, `img[alt="${prompt}"]`)).toBe('1080 × 1080')
    const sent = (await services.basar.googlePrompts()).filter((text) => text.includes(prompt))
    expect(sent).toHaveLength(1)
  })

  test('an image is in History after it is made', async ({ app, browser, screen, services }) => {
    const prompt = uniqueName('A green door in a white wall')
    const brandPath = await brandWithGeminiKey({ app, browser, screen }, services.basar.geminiKey)
    await makeImage(screen, prompt)

    await app.open(`${brandPath}/history`)

    const label = `Image for Instagram Post: ${prompt}`
    await expect(screen.getByRole('link', label)).toBeVisible()
    await expect.poll(() => loadedSize(browser, `a[aria-label="${label}"] img`)).toBe('1080 × 1080')
  })

  test('a User makes a video', async ({ app, browser, screen, services }) => {
    const prompt = uniqueName('Steam rises from a coffee cup')
    await brandWithGeminiKey({ app, browser, screen }, services.basar.geminiKey)

    await makeVideo(screen, prompt)

    await expect.poll(() => loadedSize(browser, `video[aria-label="${prompt}"]`)).toBe('720 × 1280')
    const sent = (await services.basar.googlePrompts()).filter((text) => text.includes(prompt))
    expect(sent).toHaveLength(1)
  })

  test('a video is in History after it is made', async ({ app, browser, screen, services }) => {
    const prompt = uniqueName('A boat crosses the river')
    const brandPath = await brandWithGeminiKey({ app, browser, screen }, services.basar.geminiKey)
    await makeVideo(screen, prompt)

    await app.open(`${brandPath}/history`)

    const label = `Video for Instagram Reel: ${prompt}`
    await expect(screen.getByRole('link', label)).toBeVisible()
    await expect.poll(() => loadedSize(browser, `a[aria-label="${label}"] video`)).toBe('720 × 1280')
  })
})
