import { randomUUID } from 'node:crypto'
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

  test('a long Brand name with no spaces wraps inside the card, clear of the status badge', async ({
    app,
    browser,
    screen,
  }) => {
    // 120 characters is the longest name a Brand can have.
    const name = randomUUID().replaceAll('-', '').repeat(4).slice(0, 120)
    await createBrand({ app, screen }, name)
    await app.open('/brands')
    await screen.getByRole('heading', name).waitFor()
    // Measure the text itself: the heading's box can be narrower than the text that runs out of it.
    const layout = () =>
      browser.evaluate((brandName) => {
        const heading = Array.from(document.querySelectorAll('a h3')).find((h) => h.textContent === brandName)
        const card = heading?.closest('a')
        const column = heading?.parentElement?.getBoundingClientRect()
        const badge = card?.querySelector('[aria-label^="Brand kit status"]')?.getBoundingClientRect()
        if (!heading || !card || !column || !badge) return null
        const range = document.createRange()
        range.selectNodeContents(heading)
        const text = range.getBoundingClientRect()
        const cardBox = card.getBoundingClientRect()
        // Half a pixel of slack for rounding.
        const isInside = (box: DOMRect, outer: DOMRect) =>
          box.left >= outer.left - 0.5 &&
          box.right <= outer.right + 0.5 &&
          box.top >= outer.top - 0.5 &&
          box.bottom <= outer.bottom + 0.5
        return {
          nameInsideItsColumn: isInside(text, column),
          nameInsideCard: isInside(text, cardBox),
          badgeInsideCard: isInside(badge, cardBox),
          nameTouchesBadge:
            text.left < badge.right && badge.left < text.right && text.top < badge.bottom && badge.top < text.bottom,
        }
      }, name)

    for (const width of [360, 390, 768, 1280]) {
      await browser.setViewport({ width, height: 844 })
      await expect.poll(layout).toEqual({
        nameInsideItsColumn: true,
        nameInsideCard: true,
        badgeInsideCard: true,
        nameTouchesBadge: false,
      })
    }
  })

  test('a Brand name with spaces wraps between words on a phone', async ({ app, browser, screen }) => {
    const name = uniqueName('Extraordinary Mediterranean Marketplaces')
    await createBrand({ app, screen }, name)
    await app.open('/brands')
    await screen.getByRole('heading', name).waitFor()
    const wrapping = () =>
      browser.evaluate((brandName) => {
        const heading = Array.from(document.querySelectorAll('a h3')).find((h) => h.textContent === brandName)
        const text = heading?.firstChild
        if (!text) return null
        const linesOf = (start: number, end: number) => {
          const range = document.createRange()
          range.setStart(text, start)
          range.setEnd(text, end)
          return range.getClientRects().length
        }
        return {
          wraps: linesOf(0, brandName.length) > 1,
          splitWords: Array.from(brandName.matchAll(/\S+/g))
            .filter((word) => linesOf(word.index, word.index + word[0].length) > 1)
            .map((word) => word[0]),
        }
      }, name)

    for (const width of [360, 390]) {
      await browser.setViewport({ width, height: 844 })
      await expect.poll(wrapping).toEqual({ wraps: true, splitWords: [] })
    }
  })
})
