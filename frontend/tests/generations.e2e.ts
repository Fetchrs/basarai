import { setTimeout as sleep } from 'node:timers/promises'
import type { Browser } from '@e2e-dev/web'
import { expect, type App, type Screen } from 'e2e'
import { SIGNED_IN, createBrand, test, uniqueName } from './fixtures'

type Page = { app: App; browser: Browser; screen: Screen }

test.describe('Generations', { session: SIGNED_IN }, () => {
  async function addKey(
    { app, screen }: Pick<Page, 'app' | 'screen'>, brandPath: string, provider: string, key: string,
  ) {
    await app.open(`${brandPath}/keys`)
    await screen.getByRole('button', 'Add key').tap()
    const dialog = screen.getByRole('dialog')
    await dialog.getByRole('radio', provider).tap()
    await dialog.getByLabel('API key').fill(key)
    await dialog.getByRole('button', 'Add key').tap()
    await screen.getByRole('radio', `${provider} (1)`).waitFor()
  }

  /** A new Brand with one key, for this Provider. Returns the address of its page, where Generations are made. */
  async function brandWithKey(
    { app, browser, screen }: Page,
    provider: 'Gemini' | 'OpenRouter',
    key: string,
  ) {
    await createBrand({ app, screen }, uniqueName('Nile Coffee'))
    const brandPath = new URL(await browser.url()).pathname

    await addKey({ app, screen }, brandPath, provider, key)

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
    await brandWithKey({ app, browser, screen }, 'Gemini', services.basar.geminiKey)

    await makeImage(screen, prompt)

    await expect.poll(() => loadedSize(browser, `img[alt="${prompt}"]`)).toBe('1080 × 1080')
    const sent = (await services.basar.googlePrompts()).filter((text) => text.includes(prompt))
    expect(sent).toHaveLength(1)
  })

  test('an image is in History after it is made', async ({ app, browser, screen, services }) => {
    const prompt = uniqueName('A green door in a white wall')
    const brandPath = await brandWithKey({ app, browser, screen }, 'Gemini', services.basar.geminiKey)
    await makeImage(screen, prompt)

    await app.open(`${brandPath}/history`)

    const label = `Image for Instagram Post: ${prompt}`
    await expect(screen.getByRole('link', label)).toBeVisible()
    await expect.poll(() => loadedSize(browser, `a[aria-label="${label}"] img`)).toBe('1080 × 1080')
  })

  test('a Brand with only an OpenRouter key makes an image', async ({ app, browser, screen, services }) => {
    const prompt = uniqueName('A paper lantern over a quiet street')
    const brandPath = await brandWithKey(
      { app, browser, screen }, 'OpenRouter', services.basar.openrouterKey,
    )
    await screen.getByRole('radio', /Story\s*Instagram/).tap()

    await makeImage(screen, prompt)

    await expect.poll(() => loadedSize(browser, `img[alt="${prompt}"]`)).toBe('1080 × 1920')
    const sent = (await services.basar.openrouterPrompts()).filter((text) => text.includes(prompt))
    expect(sent).toHaveLength(1)

    await app.open(`${brandPath}/history?provider=openrouter`)
    await expect(screen.getByRole('link', `Image for Instagram Story: ${prompt}`)).toBeVisible()
  })

  test('a Provider picked while the keys still load stays picked', async ({ app, browser, screen, services }) => {
    const prompt = uniqueName('A tram in the rain')
    const page = { app, browser, screen }
    const brandPath = await brandWithKey(page, 'Gemini', services.basar.geminiKey)
    await addKey(page, brandPath, 'OpenRouter', services.basar.openrouterKey)
    await browser.route('**/api/brands/*/keys', async (route) => {
      await sleep(3_000)
      await route.continue()
    })
    const keysLoaded = browser.waitForResponse('**/api/brands/*/keys')

    await app.open(brandPath)
    await screen.getByRole('radio', 'OpenRouter').tap()
    await keysLoaded
    await makeImage(screen, prompt)

    const sent = (await services.basar.openrouterPrompts()).filter((text) => text.includes(prompt))
    expect(sent).toHaveLength(1)
  })

  test('a key OpenRouter refuses shows as Invalid with its reason', async ({ app, browser, screen }) => {
    await createBrand({ app, screen }, uniqueName('Nile Coffee'))
    const brandPath = new URL(await browser.url()).pathname

    await addKey({ app, screen }, brandPath, 'OpenRouter', 'not-a-real-key')

    await expect(screen.getByText('Invalid: User not found.')).toBeVisible()
  })

  test('a User out of OpenRouter credits reads where to add more', async ({ app, browser, screen, services }) => {
    await brandWithKey(
      { app, browser, screen }, 'OpenRouter', services.basar.openrouterKeyWithoutCredits,
    )

    await screen.getByPlaceholder('Describe the image…').fill(uniqueName('A lighthouse at noon'))
    await screen.getByRole('button', 'Generate').tap()

    await expect(screen.getByText(/OpenRouter account is out of credits/)).toBeVisible()
    await expect(screen.getByRole('link', 'Add credits')).toBeVisible()
  })

  test('a User makes a video', async ({ app, browser, screen, services }) => {
    const prompt = uniqueName('Steam rises from a coffee cup')
    await brandWithKey({ app, browser, screen }, 'Gemini', services.basar.geminiKey)

    await makeVideo(screen, prompt)

    await expect.poll(() => loadedSize(browser, `video[aria-label="${prompt}"]`)).toBe('720 × 1280')
    const sent = (await services.basar.googlePrompts()).filter((text) => text.includes(prompt))
    expect(sent).toHaveLength(1)
  })

  test('a video is in History after it is made', async ({ app, browser, screen, services }) => {
    const prompt = uniqueName('A boat crosses the river')
    const brandPath = await brandWithKey({ app, browser, screen }, 'Gemini', services.basar.geminiKey)
    await makeVideo(screen, prompt)

    await app.open(`${brandPath}/history`)

    const label = `Video for Instagram Reel: ${prompt}`
    await expect(screen.getByRole('link', label)).toBeVisible()
    await expect.poll(() => loadedSize(browser, `a[aria-label="${label}"] video`)).toBe('720 × 1280')
  })
})
