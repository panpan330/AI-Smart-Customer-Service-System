import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useAdminStatsStore } from '../stores/adminStats'
import { useAuth } from '../stores/auth'

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response
}

function envelope(data: unknown, requestId = 'r'): Response {
  return jsonResponse({ data, request_id: requestId })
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

function session(id: string, intent: string | null = 'complaint') {
  return {
    id,
    title: '会话',
    status: 'active',
    user: { user_id: 'u1', account: 'a***@example.com' },
    message_count: 3,
    intent,
    has_dislike: false,
    last_message_at: null,
    created_at: '2026-09-01T00:00:00.000Z',
  }
}

describe('useAdminStatsStore', () => {
  let store: ReturnType<typeof useAdminStatsStore>

  beforeEach(() => {
    vi.unstubAllGlobals()
    useAuth().token.value = 'tok'
    store = useAdminStatsStore()
    store.clear()
  })

  it('loadSessions fills list and meta', async () => {
    stubFetch({
      '/api/v1/admin/sessions': () =>
        jsonResponse({
          data: { items: [session('s1')] },
          meta: { page: 1, page_size: 20, total: 1, total_pages: 1 },
          request_id: 'r',
        }),
    })
    await store.loadSessions(1)
    expect(store.sessions.value).toHaveLength(1)
    expect(store.sessions.value[0].user.account).toBe('a***@example.com')
    expect(store.sessionsMeta.value?.total).toBe(1)
  })

  it('loadSessions sets error on failure', async () => {
    stubFetch({
      '/api/v1/admin/sessions': () =>
        jsonResponse({ error: { code: 'FORBIDDEN', message: '无权访问', retryable: false } }, 403),
    })
    await store.loadSessions(1)
    expect(store.sessionsError.value).toBe('无权访问')
  })

  it('loadOverview and loadDaily fill metrics', async () => {
    stubFetch({
      '/api/v1/admin/metrics/overview': () =>
        envelope({
          accepted_questions: 10,
          completed_answers: 8,
          fallback_answers: 1,
          failed_answers: 1,
          fallback_rate: 0.1,
          positive_feedback: 5,
          negative_feedback: 0,
          average_first_token_latency_ms: 900,
        }),
      '/api/v1/admin/metrics/questions/daily': () =>
        envelope({
          timezone: 'Asia/Shanghai',
          items: [{ date: '2026-09-01', accepted_questions: 2, completed_answers: 1, fallback_answers: 0, failed_answers: 0 }],
        }),
    })
    await store.loadOverview()
    await store.loadDaily()
    expect(store.overview.value?.accepted_questions).toBe(10)
    expect(store.dailyItems.value[0].date).toBe('2026-09-01')
  })

  it('loadFeedback fills and errors', async () => {
    stubFetch({
      '/api/v1/admin/feedback': () =>
        jsonResponse({
          data: {
            items: [{ id: 'f1', user: { user_id: 'u1', account: null }, session_id: 's1', rating: 'dislike', comment: null, question_summary: 'q', answer_summary: null, citation_count: 2, created_at: '2026-09-01T00:00:00.000Z' }],
          },
          meta: { page: 1, page_size: 20, total: 1, total_pages: 1 },
          request_id: 'r',
        }),
    })
    await store.loadFeedback(1)
    expect(store.feedbacks.value).toHaveLength(1)
    expect(store.feedbacks.value[0].rating).toBe('dislike')

    stubFetch({
      '/api/v1/admin/feedback': () =>
        jsonResponse({ error: { code: 'INTERNAL', message: '服务器错误', retryable: true } }, 500),
    })
    await store.loadFeedback(1)
    expect(store.feedbackError.value).toBe('服务器错误')
  })

  it('clear resets adminStats state', async () => {
    store.sessions.value = [session('s1')]
    store.overview.value = { accepted_questions: 1, completed_answers: 1, fallback_answers: 0, failed_answers: 0, fallback_rate: 0, positive_feedback: 0, negative_feedback: 0, average_first_token_latency_ms: 0 }
    store.clear()
    expect(store.sessions.value).toEqual([])
    expect(store.overview.value).toBeNull()
    expect(store.activeSession.value).toBeNull()
  })
})
