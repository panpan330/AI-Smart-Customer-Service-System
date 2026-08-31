import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { TokenResponse } from '../types'

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response
}

const USER = {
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

async function freshRouter() {
  vi.resetModules()
  const mod = await import('../router')
  const authMod = await import('../stores/auth')
  return { router: mod.router, safeRedirect: mod.safeRedirect, auth: authMod.useAuth() }
}

describe('safeRedirect', () => {
  it('allows internal paths', async () => {
    const { safeRedirect } = await freshRouter()
    expect(safeRedirect('/status')).toBe('/status')
    expect(safeRedirect('/')).toBe('/')
  })

  it('rejects external and protocol-relative redirects', async () => {
    const { safeRedirect } = await freshRouter()
    expect(safeRedirect('https://evil.example')).toBe('/')
    expect(safeRedirect('//evil.example')).toBe('/')
    expect(safeRedirect('/\\evil')).toBe('/')
    expect(safeRedirect(null)).toBe('/')
    expect(safeRedirect(undefined)).toBe('/')
  })
})

describe('router guards', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
    sessionStorage.clear()
  })

  it('redirects unauthenticated user from / to /login with redirect query', async () => {
    // 登录页引入 @phosphor-icons/vue 后，resetModules 后首次动态导入需重新
    // 求值全量图标入口，耗时数秒；仅放宽本用例超时，断言不变。
    const { router } = await freshRouter()
    await router.push('/')
    expect(router.currentRoute.value.name).toBe('login')
    expect(router.currentRoute.value.query.redirect).toBe('/')
  }, 30_000)

  it('blocks guest pages when already authenticated', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse({ data: tokenResponse(), request_id: 'x' })),
    )
    const { router, auth } = await freshRouter()
    await auth.login('alice@example.com', 'ExamplePass123!')
    await router.push('/login')
    expect(router.currentRoute.value.name).toBe('workspace')
  })

  it('allows public /status without auth', async () => {
    const { router } = await freshRouter()
    await router.push('/status')
    expect(router.currentRoute.value.name).toBe('status')
  })

  it('unknown paths redirect to / (then guard to /login when unauthenticated)', async () => {
    const { router } = await freshRouter()
    await router.push('/no-such-page')
    expect(router.currentRoute.value.name).toBe('login')
  })

  it('non-admin user is redirected away from admin routes', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) =>
        jsonResponse(
          String(url).includes('/auth/me')
            ? { data: USER, request_id: 'x' }
            : { data: tokenResponse(), request_id: 'x' },
        ),
      ),
    )
    const { router, auth } = await freshRouter()
    await auth.login('alice@example.com', 'ExamplePass123!')
    await router.push('/admin/knowledge-bases')
    expect(router.currentRoute.value.name).toBe('workspace')
  })

  it('admin user can open admin knowledge bases route', async () => {
    const adminUser = { ...USER, role: 'admin' }
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) =>
        jsonResponse(
          String(url).includes('/auth/me')
            ? { data: adminUser, request_id: 'x' }
            : { data: { ...tokenResponse(), user: adminUser }, request_id: 'x' },
        ),
      ),
    )
    const { router, auth } = await freshRouter()
    await auth.login('alice@example.com', 'ExamplePass123!')
    await router.push('/admin/knowledge-bases')
    expect(router.currentRoute.value.name).toBe('admin-knowledge-bases')
  })
})
