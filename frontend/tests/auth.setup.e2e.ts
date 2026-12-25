import { expect } from 'e2e'
import { SIGNED_IN, logIn, test } from './fixtures'

test.setup('sign in for the other tests', { sessions: [SIGNED_IN] }, async ({ app, browser, screen, session }) => {
  await logIn({ app, screen })
  await expect(browser).toHaveURL('/brands')
  await session.save(SIGNED_IN)
})
