import { expect } from 'e2e'
import { logIn, test } from './fixtures'

test('a User logs in with email and password', async ({ app, browser, screen }) => {
  await logIn({ app, screen })

  await expect(browser).toHaveURL('/brands')
  await expect(screen.getByRole('heading', 'Brands')).toBeVisible()
})
