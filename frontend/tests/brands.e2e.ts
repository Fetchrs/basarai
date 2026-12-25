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
})
