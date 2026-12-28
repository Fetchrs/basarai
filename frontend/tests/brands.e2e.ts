import { expect } from 'e2e'
import { SIGNED_IN, createBrand, test, uniqueName } from './fixtures'

test.describe('Brands', { session: SIGNED_IN }, () => {
  test('clicking a Brand card does not open the Brand', async ({ app, browser, screen }) => {
    const picked = uniqueName('Nile Coffee')
    const other = uniqueName('Delta Tea')
    await createBrand({ app, screen }, picked)
    const pickedUrl = await browser.url()
    await createBrand({ app, screen }, other)
    await app.open('/brands')

    // Newest first, so the picked Brand is below the other one.
    await screen.getByRole('link').filter({ has: screen.getByRole('heading', picked) }).tap()
    // Give a working link time to open the Brand, so this fails if the card opens again.
    const opened = await browser.waitForURL(pickedUrl, { timeout: 5_000 }).then(() => true, () => false)

    expect(opened).toBe(false)
    await expect(browser).toHaveURL('/brands')
  })
})
