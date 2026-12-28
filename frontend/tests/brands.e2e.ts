import { expect } from 'e2e'
import { SIGNED_IN, createBrand, generatePageOf, test, uniqueName } from './fixtures'

test.describe('Brands', { session: SIGNED_IN }, () => {
  test('a User opens the Brand they pick', async ({ app, screen }) => {
    const picked = uniqueName('Nile Coffee')
    const other = uniqueName('Delta Tea')
    await createBrand({ app, screen }, picked)
    await createBrand({ app, screen }, other)
    await app.open('/brands')

    // Newest first, so the picked Brand is below the other one.
    await screen.getByRole('link').filter({ has: screen.getByRole('heading', picked) }).tap()

    await expect(generatePageOf(screen, picked)).toBeVisible()
  })

  test('the logo on a Brand card is smaller on a phone', async ({ app, browser, screen }) => {
    const name = uniqueName('Nile Coffee')
    await createBrand({ app, screen }, name)
    await app.open('/brands')
    await screen.getByRole('heading', name).waitFor()
    // No matcher reads a size, so measure the logo on this Brand's card.
    const logoSize = () =>
      browser.evaluate((brandName) => {
        const heading = Array.from(document.querySelectorAll('a h3')).find((h) => h.textContent === brandName)
        const box = heading?.closest('a')?.querySelector('[title]')?.getBoundingClientRect()
        return box ? [box.width, box.height] : null
      }, name)

    await browser.setViewport({ width: 1280, height: 800 })
    await expect.poll(logoSize).toEqual([72, 72])

    await browser.setViewport({ width: 390, height: 844 })
    await expect.poll(logoSize).toEqual([48, 48])
  })
})
