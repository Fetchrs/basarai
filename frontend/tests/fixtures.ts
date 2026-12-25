import { randomUUID } from 'node:crypto'
import { test as base } from '@e2e-dev/web'
import { credentials, type App, type Screen } from 'e2e'
import type config from '../e2e.config'

export const test = base.extend<object, object, typeof config>({})

/** The name the signed-in browser state is saved under; auth.setup.e2e.ts saves it. */
export const SIGNED_IN = 'tester'

export const uniqueName = (name: string) => `${name} ${randomUUID().slice(0, 8)}`

export async function logIn({ app, screen }: { app: App; screen: Screen }) {
  const tester = credentials.user('tester')
  await app.open('/login')
  await screen.getByLabel('Email').fill(tester.username)
  await screen.getByLabel('Password').fill(tester.password)
  await screen.getByRole('button', 'Log in').tap()
}

/** Ends on the new Brand's own page. */
export async function createBrand({ app, screen }: { app: App; screen: Screen }, name: string) {
  await app.open('/brands')
  // An empty list has a second "Create brand" button under it; the first is always there.
  await screen.getByRole('button', 'Create brand').first().tap()
  await screen.getByLabel('Brand name').fill(name)
  await screen.getByRole('button', 'Create').tap()
  await generatePageOf(screen, name).waitFor()
}

/** The line only this Brand's own page shows. */
export const generatePageOf = (screen: Screen, brandName: string) =>
  screen.getByText(`Describe the image. Basar paints it in ${brandName}'s voice.`)
