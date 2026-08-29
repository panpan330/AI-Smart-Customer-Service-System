import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useAuth } from '../stores/auth'
import { useSessionStore } from '../stores/session'
import type { ChatMessage } from '../types'

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response
}

function noBodyResponse(): Response {
  return {
    ok: true,
    status: 204,
    json: async () => {
      throw new SyntaxError('no body')
    },
  } as unknown as Response
}

function message(id: string, sequence_no: number, role: 'user' | 'assistant'): ChatMessage {
  return {
    id,
    sequence_no,
    role,
    content: `内容-${sequence_no}`,
    status: 'COMPLETED',
    intent: null,
    finish_reason: role === 'assistant' ? 'normal' : null,
    citations: [],
    suggestions: [],
    feedback: null,
    created_at: '2026-08-29T02:40:01.000Z',
  }
}

function stubFetch(routes: Record<string, (url: string, init?: RequestInit) => Response>) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const u = String(url)
      for (const [pattern, handler] of Object.entries(routes)) {
        if (u.includes(pattern)) {
          return handler(u, init)
        }
      }
      throw new Error(`unexpected fetch: ${u}`)
    }),
  )
}

describe('useSessionStore', () => {
  let store: ReturnType<typeof useSessionStore>

  beforeEach(() => {
    vi.unstubAllGlobals()
    useAuth().token.value = 'tok'
    store = useSessionStore()
    store.clear()
  })

  it('loadSessions fills list and meta', async () => {
    stubFetch({
      '/api/v1/sessions?page=1&page_size=20': () =>
        jsonResponse({
          data: {
            items: [
              {
                id: 's1',
                title: '会话一',
                status: 'active',
                message_count: 2,
                last_message_preview: '预览',
                last_message_at: '2026-08-29T02:40:01.000Z',
                created_at: '2026-08-29T02:35:00.000Z',
              },
            ],
          },
          meta: { page: 1, page_size: 20, total: 1, total_pages: 1 },
          request_id: 'r',
        }),
    })
    await store.loadSessions(1)
    expect(store.sessions.value).toHaveLength(1)
    expect(store.sessions.value[0].title).toBe('会话一')
    expect(store.sessionsMeta.value?.total).toBe(1)
    expect(store.sessionsLoading.value).toBe(false)
  })

  it('loadSessions records error on failure', async () => {
    stubFetch({
      '/api/v1/sessions?page=1&page_size=20': () =>
        jsonResponse(
          { error: { code: 'INTERNAL_ERROR', message: '服务器内部错误', details: {}, retryable: false }, request_id: 'r' },
          500,
        ),
    })
    await store.loadSessions(1)
    expect(store.sessionsError.value).toBeTruthy()
    expect(store.sessions.value).toEqual([])
  })

  it('createSession posts and refreshes the list', async () => {
    stubFetch({
      '/api/v1/sessions?page=1&page_size=20': () =>
        jsonResponse({
          data: { items: [] },
          meta: { page: 1, page_size: 20, total: 0, total_pages: 0 },
          request_id: 'r',
        }),
      '/api/v1/sessions': (_u, init) => {
        expect(JSON.parse(String(init?.body))).toEqual({ title: '咨询' })
        return jsonResponse(
          {
            data: {
              id: 's-new',
              title: '咨询',
              status: 'active',
              message_count: 0,
              last_message_at: null,
              created_at: '2026-08-29T02:35:00.000Z',
              updated_at: '2026-08-29T02:35:00.000Z',
            },
            request_id: 'r',
          },
          201,
        )
      },
    })
    const detail = await store.createSession('咨询')
    expect(detail.id).toBe('s-new')
    expect(store.creatingSession.value).toBe(false)
  })

  it('createSession failure sets createError and rethrows', async () => {
    stubFetch({
      '/api/v1/sessions': () =>
        jsonResponse(
          { error: { code: 'VALIDATION_ERROR', message: '请求参数校验失败', details: {}, retryable: false }, request_id: 'r' },
          422,
        ),
    })
    await expect(store.createSession(null)).rejects.toBeTruthy()
    expect(store.createError.value).toBeTruthy()
  })

  it('openSession loads detail and first page', async () => {
    stubFetch({
      '/api/v1/sessions/s1/messages?after_sequence_no=0&limit=50': () =>
        jsonResponse({
          data: { items: [message('m1', 1, 'user'), message('m2', 2, 'assistant')], has_more: true, next_after_sequence_no: 2 },
          request_id: 'r',
        }),
      '/api/v1/sessions/s1': () =>
        jsonResponse({
          data: {
            id: 's1',
            title: '会话一',
            status: 'active',
            message_count: 2,
            last_message_at: '2026-08-29T02:40:01.000Z',
            created_at: '2026-08-29T02:35:00.000Z',
            updated_at: '2026-08-29T02:40:01.000Z',
          },
          request_id: 'r',
        }),
    })
    await store.openSession('s1')
    expect(store.activeSession.value?.title).toBe('会话一')
    expect(store.messages.value).toHaveLength(2)
    expect(store.hasMore.value).toBe(true)
    expect(store.nextAfterSequenceNo.value).toBe(2)
  })

  it('openSession 404 clears the active session', async () => {
    stubFetch({
      '/api/v1/sessions/missing': () =>
        jsonResponse(
          { error: { code: 'SESSION_NOT_FOUND', message: '会话不存在或无法访问', details: {}, retryable: false }, request_id: 'r' },
          404,
        ),
    })
    await store.openSession('missing')
    expect(store.activeSession.value).toBeNull()
    expect(store.messages.value).toEqual([])
    expect(store.messagesError.value).toBeTruthy()
  })

  it('loadMoreMessages merges deduplicated sorted messages', async () => {
    stubFetch({
      '/api/v1/sessions/s1/messages?after_sequence_no=0&limit=50': () =>
        jsonResponse({
          data: { items: [message('m1', 1, 'user'), message('m2', 2, 'assistant')], has_more: true, next_after_sequence_no: 2 },
          request_id: 'r',
        }),
      '/api/v1/sessions/s1/messages?after_sequence_no=2&limit=50': () =>
        jsonResponse({
          data: {
            items: [
              message('m3', 3, 'user'),
              message('m2x', 2, 'assistant'),
            ],
            has_more: false,
            next_after_sequence_no: 3,
          },
          request_id: 'r',
        }),
      '/api/v1/sessions/s1': () =>
        jsonResponse({
          data: { id: 's1', title: '会话一', status: 'active', message_count: 3, last_message_at: null, created_at: '2026-08-29T02:35:00.000Z', updated_at: '2026-08-29T02:35:00.000Z' },
          request_id: 'r',
        }),
    })
    await store.openSession('s1')
    await store.loadMoreMessages()
    expect(store.messages.value.map((m) => m.sequence_no)).toEqual([1, 2, 3])
    expect(store.hasMore.value).toBe(false)
    expect(store.loadingMore.value).toBe(false)
  })

  it('loadMoreMessages does nothing when has_more is false', async () => {
    stubFetch({
      '/api/v1/sessions/s1/messages?after_sequence_no=0&limit=50': () =>
        jsonResponse({
          data: { items: [message('m1', 1, 'user')], has_more: false, next_after_sequence_no: 1 },
          request_id: 'r',
        }),
      '/api/v1/sessions/s1': () =>
        jsonResponse({
          data: { id: 's1', title: '会话一', status: 'active', message_count: 1, last_message_at: null, created_at: '2026-08-29T02:35:00.000Z', updated_at: '2026-08-29T02:35:00.000Z' },
          request_id: 'r',
        }),
    })
    await store.openSession('s1')
    const fetchCalls = vi.mocked(fetch).mock.calls.length
    await store.loadMoreMessages()
    expect(vi.mocked(fetch).mock.calls.length).toBe(fetchCalls)
  })

  it('saveFeedback updates the local message feedback', async () => {
    stubFetch({
      '/api/v1/sessions/s1/messages?after_sequence_no=0&limit=50': () =>
        jsonResponse({
          data: { items: [message('m2', 2, 'assistant')], has_more: false, next_after_sequence_no: 2 },
          request_id: 'r',
        }),
      '/api/v1/sessions/s1': () =>
        jsonResponse({
          data: { id: 's1', title: '会话一', status: 'active', message_count: 1, last_message_at: null, created_at: '2026-08-29T02:35:00.000Z', updated_at: '2026-08-29T02:35:00.000Z' },
          request_id: 'r',
        }),
      '/api/v1/messages/m2/feedback': (_u, init) => {
        expect(String(init?.method)).toBe('PUT')
        expect(JSON.parse(String(init?.body))).toEqual({ rating: 'like', comment: '好' })
        return jsonResponse(
          {
            data: {
              id: 'fb1',
              message_id: 'm2',
              rating: 'like',
              comment: '好',
              created_at: '2026-08-29T02:42:00.000Z',
              updated_at: '2026-08-29T02:42:00.000Z',
            },
            request_id: 'r',
          },
          201,
        )
      },
    })
    await store.openSession('s1')
    await store.saveFeedback('m2', { rating: 'like', comment: '好' })
    expect(store.messages.value[0].feedback?.rating).toBe('like')
    expect(store.messages.value[0].feedback?.comment).toBe('好')
  })

  it('removeFeedback clears feedback locally after DELETE', async () => {
    stubFetch({
      '/api/v1/sessions/s1/messages?after_sequence_no=0&limit=50': () =>
        jsonResponse({
          data: {
            items: [
              {
                ...message('m2', 2, 'assistant'),
                feedback: {
                  id: 'fb1',
                  message_id: 'm2',
                  rating: 'like',
                  comment: '好',
                  created_at: '2026-08-29T02:42:00.000Z',
                  updated_at: '2026-08-29T02:42:00.000Z',
                },
              },
            ],
            has_more: false,
            next_after_sequence_no: 2,
          },
          request_id: 'r',
        }),
      '/api/v1/sessions/s1': () =>
        jsonResponse({
          data: { id: 's1', title: '会话一', status: 'active', message_count: 1, last_message_at: null, created_at: '2026-08-29T02:35:00.000Z', updated_at: '2026-08-29T02:35:00.000Z' },
          request_id: 'r',
        }),
      '/api/v1/messages/m2/feedback': (_u, init) => {
        expect(String(init?.method)).toBe('DELETE')
        return noBodyResponse()
      },
    })
    await store.openSession('s1')
    expect(store.messages.value[0].feedback).not.toBeNull()
    await store.removeFeedback('m2')
    expect(store.messages.value[0].feedback).toBeNull()
  })

  it('clear resets all conversation state', async () => {
    stubFetch({
      '/api/v1/sessions?page=1&page_size=20': () =>
        jsonResponse({
          data: { items: [] },
          meta: { page: 1, page_size: 20, total: 0, total_pages: 0 },
          request_id: 'r',
        }),
    })
    await store.loadSessions(1)
    store.clear()
    expect(store.sessions.value).toEqual([])
    expect(store.activeSession.value).toBeNull()
    expect(store.messages.value).toEqual([])
    expect(store.hasMore.value).toBe(false)
  })
})
