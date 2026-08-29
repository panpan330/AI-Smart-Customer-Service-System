import { beforeEach, describe, expect, it, vi } from 'vitest'

import {
  createSession,
  deleteFeedback,
  getMessages,
  listSessions,
  putFeedback,
} from '../api/client'

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response
}

function noBodyResponse(status = 204): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => {
      throw new SyntaxError('Unexpected end of JSON input')
    },
  } as unknown as Response
}

describe('conversation client', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
  })

  it('listSessions builds query and keeps the envelope with meta', async () => {
    const fetchMock = vi.fn(async (url: string) => {
      expect(String(url)).toContain('/api/v1/sessions?page=2&page_size=20')
      expect(String(url)).toContain('status=active')
      return jsonResponse({
        data: { items: [] },
        meta: { page: 2, page_size: 20, total: 0, total_pages: 0 },
        request_id: 'req-1',
      })
    })
    vi.stubGlobal('fetch', fetchMock)
    const result = await listSessions(
      { page: 2, page_size: 20, status: 'active' },
      'tok',
    )
    expect(result.meta.total).toBe(0)
    expect(result.data.items).toEqual([])
    expect(result.request_id).toBe('req-1')
  })

  it('createSession posts JSON with Bearer token', async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      const headers = init?.headers as Record<string, string>
      expect(headers.Authorization).toBe('Bearer tok')
      expect(JSON.parse(String(init?.body))).toEqual({ title: null })
      expect(String(init?.method)).toBe('POST')
      return jsonResponse({
        data: { id: 's1', title: '新对话' },
        request_id: 'req-1',
      })
    })
    vi.stubGlobal('fetch', fetchMock)
    const detail = await createSession({ title: null }, 'tok')
    expect(detail.id).toBe('s1')
    expect(detail.title).toBe('新对话')
  })

  it('getMessages sends cursor query', async () => {
    const fetchMock = vi.fn(async (url: string) => {
      expect(String(url)).toContain(
        '/api/v1/sessions/s1/messages?after_sequence_no=3&limit=50',
      )
      return jsonResponse({
        data: { items: [], has_more: false, next_after_sequence_no: 3 },
        request_id: 'req-1',
      })
    })
    vi.stubGlobal('fetch', fetchMock)
    const page = await getMessages(
      's1',
      { after_sequence_no: 3, limit: 50 },
      'tok',
    )
    expect(page.has_more).toBe(false)
    expect(page.next_after_sequence_no).toBe(3)
  })

  it('putFeedback sends PUT with rating/comment', async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      expect(String(init?.method)).toBe('PUT')
      expect(JSON.parse(String(init?.body))).toEqual({
        rating: 'dislike',
        comment: '改进',
      })
      return jsonResponse(
        {
          data: {
            id: 'fb1',
            message_id: 'm1',
            rating: 'dislike',
            comment: '改进',
          },
          request_id: 'req-1',
        },
        201,
      )
    })
    vi.stubGlobal('fetch', fetchMock)
    const fb = await putFeedback(
      'm1',
      { rating: 'dislike', comment: '改进' },
      'tok',
    )
    expect(fb.id).toBe('fb1')
    expect(fb.rating).toBe('dislike')
  })

  it('deleteFeedback resolves undefined on 204 without body', async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      expect(String(init?.method)).toBe('DELETE')
      return noBodyResponse(204)
    })
    vi.stubGlobal('fetch', fetchMock)
    await expect(deleteFeedback('m1', 'tok')).resolves.toBeUndefined()
  })
})
