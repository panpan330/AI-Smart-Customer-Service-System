import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiRequest } from '../api/client'

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response
}

describe('apiRequest', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
  })

  it('adds Bearer token and a valid X-Request-ID header', async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      const headers = init?.headers as Record<string, string>
      expect(headers.Authorization).toBe('Bearer tok-123')
      expect(headers['X-Request-ID']).toMatch(
        /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i,
      )
      return jsonResponse({ data: { ok: true }, request_id: 'x' })
    })
    vi.stubGlobal('fetch', fetchMock)

    const result = await apiRequest<{ ok: boolean }>('/api/v1/auth/me', {
      token: 'tok-123',
    })
    expect(result).toEqual({ ok: true })
  })

  it('sends JSON body for POST', async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      const sent = JSON.parse(String(init?.body))
      expect(sent).toEqual({ account: 'alice@example.com', password: 'x' })
      return jsonResponse({ data: {}, request_id: 'x' })
    })
    vi.stubGlobal('fetch', fetchMock)

    await apiRequest('/api/v1/auth/login', {
      method: 'POST',
      body: { account: 'alice@example.com', password: 'x' },
    })
  })

  it('throws ApiError with stable code on 401', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(
          {
            error: {
              code: 'UNAUTHORIZED',
              message: '未授权或登录已失效',
              details: {},
              retryable: false,
            },
            request_id: 'x',
          },
          401,
        ),
      ),
    )
    await expect(apiRequest('/api/v1/auth/me')).rejects.toMatchObject({
      status: 401,
      code: 'UNAUTHORIZED',
    })
  })

  it('throws ApiError with code on 409', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(
          {
            error: {
              code: 'ACCOUNT_ALREADY_EXISTS',
              message: '该账号已存在',
              details: {},
              retryable: false,
            },
            request_id: 'x',
          },
          409,
        ),
      ),
    )
    await expect(apiRequest('/api/v1/auth/register')).rejects.toMatchObject({
      status: 409,
      code: 'ACCOUNT_ALREADY_EXISTS',
    })
  })

  it('surfaces network failures as ApiError', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('Failed to fetch')
      }),
    )
    await expect(apiRequest('/api/v1/auth/me')).rejects.toBeInstanceOf(Error)
  })
})
