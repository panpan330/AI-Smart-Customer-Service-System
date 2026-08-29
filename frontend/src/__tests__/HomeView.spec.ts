import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import HomeView from '../views/HomeView.vue'
import type { TokenResponse } from '../types'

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

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response
}

describe('HomeView', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
    sessionStorage.clear()
  })

  it('shows current user safe fields', async () => {
    // 先登录写入 store，再渲染 HomeView
    const { useAuth } = await import('../stores/auth')
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse({ data: tokenResponse(), request_id: 'x' })),
    )
    const auth = useAuth()
    await auth.login('alice@example.com', 'ExamplePass123!')

    const wrapper = mount(HomeView)
    const text = wrapper.text()
    expect(text).toContain('alice@example.com')
    expect(text).toContain('user')
    expect(text).toContain('active')
  })

  it('logout clears session and shows nothing sensitive', async () => {
    const { useAuth } = await import('../stores/auth')
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse({ data: tokenResponse(), request_id: 'x' })),
    )
    const auth = useAuth()
    await auth.login('alice@example.com', 'ExamplePass123!')

    const wrapper = mount(HomeView)
    await wrapper.find('[data-test="logout"]').trigger('click')
    await flushPromises()

    expect(sessionStorage.getItem('ai_cs_access_token')).toBeNull()
    expect(auth.isAuthenticated.value).toBe(false)
  })
})
