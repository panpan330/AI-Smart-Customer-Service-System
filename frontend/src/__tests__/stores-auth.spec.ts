import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { AuthUser, TokenResponse } from '../types'

const TOKEN_KEY = 'ai_cs_access_token'

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response
}

const USER: AuthUser = {
  id: '11111111-1111-1111-1111-111111111111',
  email: 'alice@example.com',
  phone: null,
  role: 'user',
  status: 'active',
  created_at: '2026-08-28T02:30:15.123Z',
}

function tokenResponse(): TokenResponse {
  return { access_token: 'jwt-token-abc', token_type: 'bearer', expires_in: 86400, user: USER }
}

async function freshAuth() {
  vi.resetModules()
  const mod = await import('../stores/auth')
  const router = { push: vi.fn() }
  mod.registerAuthRouter(router as never)
  return { auth: mod.useAuth(), router }
}

describe('auth store', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
    sessionStorage.clear()
  })

  it('saves token to sessionStorage on login and sets user', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse({ data: tokenResponse(), request_id: 'x' })),
    )
    const { auth } = await freshAuth()
    await auth.login('alice@example.com', 'ExamplePass123!')
    expect(sessionStorage.getItem(TOKEN_KEY)).toBe('jwt-token-abc')
    expect(auth.user.value?.email).toBe('alice@example.com')
    expect(auth.isAuthenticated.value).toBe(true)
  })

  it('restores user on initialize when token exists', async () => {
    sessionStorage.setItem(TOKEN_KEY, 'jwt-token-abc')
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        if (url.includes('/auth/me')) {
          return jsonResponse({ data: USER, request_id: 'x' })
        }
        throw new Error(`unexpected: ${url}`)
      }),
    )
    const { auth } = await freshAuth()
    await auth.initialize()
    expect(auth.user.value?.id).toBe(USER.id)
    expect(auth.isAuthenticated.value).toBe(true)
  })

  it('clears token when initialize hits 401', async () => {
    sessionStorage.setItem(TOKEN_KEY, 'expired-token')
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(
          {
            error: { code: 'UNAUTHORIZED', message: 'x', details: {}, retryable: false },
            request_id: 'x',
          },
          401,
        ),
      ),
    )
    const { auth } = await freshAuth()
    await auth.initialize()
    expect(sessionStorage.getItem(TOKEN_KEY)).toBeNull()
    expect(auth.isAuthenticated.value).toBe(false)
  })

  it('logout clears storage and navigates to /login', async () => {
    sessionStorage.setItem(TOKEN_KEY, 'jwt-token-abc')
    const { auth, router } = await freshAuth()
    auth.logout()
    expect(sessionStorage.getItem(TOKEN_KEY)).toBeNull()
    expect(auth.isAuthenticated.value).toBe(false)
    expect(router.push).toHaveBeenCalledWith('/login')
  })

  it('register succeeds and stores token', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse({ data: tokenResponse(), request_id: 'x' })),
    )
    const { auth } = await freshAuth()
    await auth.register({ email: 'alice@example.com', password: 'ExamplePass123!' })
    expect(sessionStorage.getItem(TOKEN_KEY)).toBe('jwt-token-abc')
    expect(auth.user.value?.role).toBe('user')
  })
})
