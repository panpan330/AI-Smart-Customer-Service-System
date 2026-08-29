import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import LoginView from '../views/LoginView.vue'
import type { TokenResponse } from '../types'

const mocks = vi.hoisted(() => ({
  push: vi.fn(),
  query: {} as Record<string, string>,
}))

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: mocks.query }),
  useRouter: () => ({ push: mocks.push }),
}))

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

describe('LoginView', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
    mocks.push.mockReset()
    mocks.query.redirect = undefined as never
    sessionStorage.clear()
  })

  it('logs in and redirects to the safe redirect target', async () => {
    mocks.query.redirect = '/status'
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        const body = JSON.parse(String(init?.body))
        expect(body).toEqual({ account: 'alice@example.com', password: 'ExamplePass123!' })
        expect(String(url)).toContain('/api/v1/auth/login')
        return jsonResponse({ data: tokenResponse(), request_id: 'x' })
      }),
    )
    const wrapper = mount(LoginView)
    await wrapper.find('[data-test="account"]').setValue('alice@example.com')
    await wrapper.find('[data-test="password"]').setValue('ExamplePass123!')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(mocks.push).toHaveBeenCalledWith('/status')
    expect(sessionStorage.getItem('ai_cs_access_token')).toBe('jwt-token-abc')
  })

  it('falls back to / when redirect is external', async () => {
    mocks.query.redirect = 'https://evil.example'
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse({ data: tokenResponse(), request_id: 'x' })),
    )
    const wrapper = mount(LoginView)
    await wrapper.find('[data-test="account"]').setValue('alice@example.com')
    await wrapper.find('[data-test="password"]').setValue('ExamplePass123!')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(mocks.push).toHaveBeenCalledWith('/')
  })

  it('shows server error message on 401', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(
          {
            error: { code: 'INVALID_CREDENTIALS', message: '账号或密码错误', details: {}, retryable: false },
            request_id: 'x',
          },
          401,
        ),
      ),
    )
    const wrapper = mount(LoginView)
    await wrapper.find('[data-test="account"]').setValue('alice@example.com')
    await wrapper.find('[data-test="password"]').setValue('WrongPass123!')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(wrapper.find('[data-test="server-error"]').text()).toContain('账号或密码错误')
    expect(mocks.push).not.toHaveBeenCalled()
  })

  it('shows network error message on fetch failure', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('Failed to fetch')
      }),
    )
    const wrapper = mount(LoginView)
    await wrapper.find('[data-test="account"]').setValue('alice@example.com')
    await wrapper.find('[data-test="password"]').setValue('ExamplePass123!')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-test="server-error"]').text()).toContain('网络错误')
  })

  it('shows field error when fields are empty', async () => {
    const wrapper = mount(LoginView)
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-test="field-error"]').text()).toContain('请输入账号和密码')
  })

  it('disables the submit button while loading', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => new Promise<Response>(() => {})), // 挂起
    )
    const wrapper = mount(LoginView)
    await wrapper.find('[data-test="account"]').setValue('alice@example.com')
    await wrapper.find('[data-test="password"]').setValue('ExamplePass123!')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect((wrapper.find('button').element as HTMLButtonElement).disabled).toBe(true)
  })

  it('renders accessible label and autocomplete attributes', () => {
    const wrapper = mount(LoginView)
    expect(wrapper.find('label[for="account"]').exists()).toBe(true)
    expect(wrapper.find('label[for="password"]').exists()).toBe(true)
    expect(wrapper.find('input[autocomplete="username"]').exists()).toBe(true)
    expect(wrapper.find('input[autocomplete="current-password"]').exists()).toBe(true)
  })
})
