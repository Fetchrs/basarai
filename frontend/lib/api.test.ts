import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { apiRequest } from './api'

type FakeClerk = NonNullable<Window['Clerk']>

function okResponse(body: unknown) {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  })
}

function sentAuthorization(fetchMock: ReturnType<typeof vi.fn>): string | null {
  const init = fetchMock.mock.calls[0][1] as RequestInit
  return new Headers(init.headers).get('Authorization')
}

describe('apiRequest', () => {
  let clerk: FakeClerk
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    vi.useFakeTimers()
    clerk = { loaded: true, session: null, signOut: vi.fn() }
    fetchMock = vi.fn().mockResolvedValue(okResponse({ ok: true }))
    vi.stubGlobal('window', { Clerk: clerk, location: { href: '' } })
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('waits for the session while Clerk is switching it in, then sends its token', async () => {
    // Clerk.setActive leaves session undefined while it navigates.
    clerk.session = undefined

    const request = apiRequest('/me')
    await vi.advanceTimersByTimeAsync(200)
    expect(fetchMock).not.toHaveBeenCalled()

    clerk.session = { getToken: async () => 'token-after-switch' }
    await vi.advanceTimersByTimeAsync(100)
    await request

    expect(sentAuthorization(fetchMock)).toBe('Bearer token-after-switch')
    expect(clerk.signOut).not.toHaveBeenCalled()
  })

  it('does not wait when Clerk says nobody is signed in', async () => {
    clerk.session = null

    await apiRequest('/me')

    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(sentAuthorization(fetchMock)).toBeNull()
  })

  it('gives up waiting after five seconds and sends the request anyway', async () => {
    clerk.session = undefined

    const request = apiRequest('/me')
    await vi.advanceTimersByTimeAsync(4900)
    expect(fetchMock).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(200)
    await request

    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(sentAuthorization(fetchMock)).toBeNull()
  })
})
