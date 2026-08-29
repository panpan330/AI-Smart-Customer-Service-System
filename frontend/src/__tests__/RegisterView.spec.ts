import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import RegisterView from '../views/RegisterView.vue'
import type { TokenResponse } from '../types'

const mocks = vi.hoisted(() => ({
  push: vi.fn(),
}))

vi.mock('vue-router', () => ({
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

describe('RegisterView', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
    mocks.push.mockReset()
    sessionStorage.clear()
  })

  it('submits only email when email identity is selected', async () => {
    let sentBody: unknown = null
    vi.stubGlobal(
      'fetch',
      vi.fn(async (_url: string, init?: RequestInit) => {
        sentBody = JSON.parse(String(init?.body))
        return jsonResponse({ data: tokenResponse(), request_id: 'x' })
      }),
    )
    const wrapper = mount(RegisterView)
    await wrapper.find('[data-test="email"]').setValue('alice@example.com')
    await wrapper.find('[data-test="password"]').setValue('ExamplePass123!')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(sentBody).toEqual({ email: 'alice@example.com', password: 'ExamplePass123!' })
    expect(mocks.push).toHaveBeenCalledWith('/')
  })

  it('submits only phone after switching identity, and password is not trimmed', async () => {
    let sentBody: Record<string, unknown> | null = null
    vi.stubGlobal(
      'fetch',
      vi.fn(async (_url: string, init?: RequestInit) => {
        sentBody = JSON.parse(String(init?.body)) as Record<string, unknown>
        return jsonResponse({ data: tokenResponse(), request_id: 'x' })
      }),
    )
    const wrapper = mount(RegisterView)
    await wrapper.find('[data-test="kind-phone"]').setValue(true)
    await wrapper.find('[data-test="phone"]').setValue('13812345678')
    await wrapper.find('[data-test="password"]').setValue('  ExamplePass123!  ')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(sentBody).toEqual({
      phone: '13812345678',
      password: '  ExamplePass123!  ', // 密码不 trim
    })
    expect(sentBody).not.toHaveProperty('email')
  })

  it('shows conflict message on 409', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(
          {
            error: { code: 'ACCOUNT_ALREADY_EXISTS', message: '该账号已存在', details: {}, retryable: false },
            request_id: 'x',
          },
          409,
        ),
      ),
    )
    const wrapper = mount(RegisterView)
    await wrapper.find('[data-test="email"]').setValue('alice@example.com')
    await wrapper.find('[data-test="password"]').setValue('ExamplePass123!')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-test="server-error"]').text()).toContain('该账号已存在')
    expect(mocks.push).not.toHaveBeenCalled()
  })

  it('shows validation message on 422', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(
          {
            error: { code: 'VALIDATION_ERROR', message: '请求参数校验失败', details: { fields: [] }, retryable: false },
            request_id: 'x',
          },
          422,
        ),
      ),
    )
    const wrapper = mount(RegisterView)
    await wrapper.find('[data-test="email"]').setValue('not-an-email')
    await wrapper.find('[data-test="password"]').setValue('ExamplePass123!')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-test="server-error"]').text()).toContain('请求参数校验失败')
  })

  it('shows 503 auth not configured error', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(
          {
            error: { code: 'AUTH_NOT_CONFIGURED', message: '认证服务未配置', details: {}, retryable: true },
            request_id: 'x',
          },
          503,
        ),
      ),
    )
    const wrapper = mount(RegisterView)
    await wrapper.find('[data-test="email"]').setValue('alice@example.com')
    await wrapper.find('[data-test="password"]').setValue('ExamplePass123!')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-test="server-error"]').text()).toContain('认证服务未配置')
  })

  it('shows network error on fetch failure', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('Failed to fetch')
      }),
    )
    const wrapper = mount(RegisterView)
    await wrapper.find('[data-test="email"]').setValue('alice@example.com')
    await wrapper.find('[data-test="password"]').setValue('ExamplePass123!')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-test="server-error"]').text()).toContain('网络错误')
  })

  it('renders labels and autocomplete for both identity modes', async () => {
    const wrapper = mount(RegisterView)
    expect(wrapper.find('label[for="email"]').exists()).toBe(true)
    expect(wrapper.find('input[autocomplete="email"]').exists()).toBe(true)
    expect(wrapper.find('label[for="password"]').exists()).toBe(true)
    expect(wrapper.find('input[autocomplete="new-password"]').exists()).toBe(true)
  })
})
