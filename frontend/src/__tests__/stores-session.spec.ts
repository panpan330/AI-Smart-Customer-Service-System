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
    status: 'completed',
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

  it('openSession clears leftover streaming state from a previous turn', async () => {
    // 回归：回答完成后 streamPhase 停在 'done'，切换/重开会话时须清空，
    // 否则最新回答会在历史下方重复显示且残留到其它会话。
    stubFetch({
      '/api/v1/sessions/s1/messages?after_sequence_no=0&limit=50': () =>
        jsonResponse({
          data: {
            items: [message('m1', 1, 'user'), message('m2', 2, 'assistant')],
            has_more: false,
            next_after_sequence_no: 2,
          },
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
    // 模拟上一轮回答留下的流式状态
    store.streamedContent.value = '残留内容'
    store.streamSources.value = [{ source_no: 1, citation_key: 'S1', document_id: 'd', document_name: 'a.txt', snippet: 'x', heading: null, page_start: null, page_end: null }]
    store.streamPhase.value = 'done'
    store.answerError.value = '残留错误'

    await store.openSession('s1')

    expect(store.streamPhase.value).toBe('idle')
    expect(store.streamedContent.value).toBe('')
    expect(store.streamSources.value).toHaveLength(0)
    expect(store.answerError.value).toBeNull()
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

describe('sendQuestion', () => {
  let store: ReturnType<typeof useSessionStore>

  beforeEach(() => {
    vi.unstubAllGlobals()
    useAuth().token.value = 'tok'
    store = useSessionStore()
    store.clear()
  })

  function sseResponse(events: string): Response {
    const encoder = new TextEncoder()
    return {
      ok: true,
      status: 200,
      body: new ReadableStream({
        start(controller) {
          controller.enqueue(encoder.encode(events))
          controller.close()
        },
      }),
    } as unknown as Response
  }

  const sessionDetail = () =>
    jsonResponse({
      data: {
        id: 's1',
        title: '会话',
        status: 'active',
        message_count: 1,
        last_message_at: null,
        created_at: '2026-08-29T02:35:00.000Z',
        updated_at: '2026-08-29T02:35:00.000Z',
      },
      request_id: 'r',
    })
  const emptyMessages = () =>
    jsonResponse({
      data: { items: [], has_more: false, next_after_sequence_no: 0 },
      request_id: 'r',
    })

  it('updates the sidebar summary when an answer reaches a terminal state', async () => {
    // 回归：回答完成后侧栏对应会话不得停留在“0 条 · 暂无消息”。
    stubFetch({
      '/answers/stream': () =>
        sseResponse(
          'event: meta\nid: r:1\ndata: {"run_id":"r","replayed":false,"quota":null}\n\n' +
            'event: delta\nid: r:3\ndata: {"content":"保修 24 个月[S1]。"}\n\n' +
            'event: done\nid: r:7\ndata: {"status":"completed","reason":"normal"}\n\n',
        ),
      '/api/v1/sessions?page=1&page_size=20': () =>
        jsonResponse({
          data: {
            items: [
              {
                id: 's1',
                title: '会话',
                status: 'active',
                message_count: 0,
                last_message_preview: null,
                last_message_at: null,
                created_at: '2026-08-29T02:35:00.000Z',
              },
            ],
          },
          meta: { page: 1, page_size: 20, total: 1, total_pages: 1 },
          request_id: 'r',
        }),
      '/api/v1/sessions/s1': sessionDetail,
      '/api/v1/sessions/s1/messages?after_sequence_no=0&limit=50': emptyMessages,
    })
    await store.loadSessions(1)
    expect(store.sessions.value[0].message_count).toBe(0)
    expect(store.sessions.value[0].last_message_preview).toBeNull()

    store.activeSessionId.value = 's1'
    store.questionDraft.value = '保修期多久'
    await store.sendQuestion()

    const summary = store.sessions.value.find((s) => s.id === 's1')
    expect(summary?.message_count).toBe(2)
    expect(summary?.last_message_preview).toBe('保修 24 个月[S1]。')
    expect(summary?.last_message_at).toBeTruthy()
  })

  it('streams deltas, sources and refreshes history on done', async () => {
    stubFetch({
      '/answers/stream': () =>
        sseResponse(
          'event: meta\nid: r:1\ndata: {"run_id":"r","replayed":false,"quota":null}\n\n' +
            'event: status\nid: r:2\ndata: {"status":"retrieving"}\n\n' +
            'event: delta\nid: r:3\ndata: {"content":"保修 24 个月[S1]。"}\n\n' +
            'event: delta\nid: r:4\ndata: {"content":"延保 199 元[S1]。"}\n\n' +
            'event: sources\nid: r:5\ndata: {"items":[{"source_no":1,"citation_key":"S1","document_id":"d","document_name":"a.txt","snippet":"片段","heading":null,"page_start":null,"page_end":null}]}\n\n' +
            'event: usage\nid: r:6\ndata: {"tokens":8,"quota_remaining":null}\n\n' +
            'event: done\nid: r:7\ndata: {"status":"completed","reason":"normal"}\n\n',
        ),
      '/api/v1/sessions/s1': sessionDetail,
      '/api/v1/sessions/s1/messages?after_sequence_no=0&limit=50': emptyMessages,
    })
    store.activeSessionId.value = 's1'
    store.questionDraft.value = '保修期多久'
    await store.sendQuestion()
    // 完成后 openSession 会清空流式临时状态（回答已落到历史列表），
    // 避免最新回答在历史下方重复显示、或残留到其它会话。
    expect(store.streamedContent.value).toBe('')
    expect(store.streamSources.value).toHaveLength(0)
    expect(store.streamPhase.value).toBe('idle')
    expect(store.sendingQuestion.value).toBe(false)
    expect(store.questionDraft.value).toBe('')
  })

  it('updates intent and suggestions state from SSE events', async () => {
    stubFetch({
      '/answers/stream': () =>
        sseResponse(
          'event: meta\nid: r:1\ndata: {"run_id":"r","replayed":false,"quota":null}\n\n' +
            'event: intent\nid: r:2\ndata: {"intent":"after_sales"}\n\n' +
            'event: route\nid: r:2b\ndata: {"strategy":"single","knowledge_bases":[{"id":"k1","name":"售后政策库"}]}\n\n' +
            'event: delta\nid: r:3\ndata: {"content":"保修 24 个月[S1]。"}\n\n' +
            'event: suggestions\nid: r:4\ndata: {"status":"ready","items":["延保多少钱一年？","在哪申请售后？"]}\n\n' +
            'event: error\nid: r:5\ndata: {"request_id":"req","run_id":"r","phase":"generating","partial_answer_saved":false,"error":{"code":"E","message":"m","retryable":false}}\n\n',
        ),
      '/api/v1/sessions/s1': sessionDetail,
      '/api/v1/sessions/s1/messages?after_sequence_no=0&limit=50': emptyMessages,
    })
    store.activeSessionId.value = 's1'
    store.questionDraft.value = '保修期多久'
    await store.sendQuestion()
    // intent、route 与 suggestions 事件在不触发 openSession 清空的路径下被消费
    expect(store.streamIntent.value).toBe('after_sales')
    expect(store.streamRoute.value).toEqual([{ id: 'k1', name: '售后政策库' }])
    expect(store.streamSuggestions.value).toEqual([
      '延保多少钱一年？',
      '在哪申请售后？',
    ])
    expect(store.streamPhase.value).toBe('error')
  })

  it('shows safe error message on stream error event', async () => {
    stubFetch({
      '/answers/stream': () =>
        sseResponse(
          'event: error\nid: r:2\ndata: {"request_id":"req","run_id":"r","phase":"generating","partial_answer_saved":true,"error":{"code":"LLM_RATE_LIMITED","message":"模型请求被限流","retryable":true}}\n\n',
        ),
      '/api/v1/sessions/s1': sessionDetail,
      '/api/v1/sessions/s1/messages?after_sequence_no=0&limit=50': emptyMessages,
    })
    store.activeSessionId.value = 's1'
    store.questionDraft.value = '问题'
    await store.sendQuestion()
    expect(store.answerError.value).toBe('模型请求被限流')
    expect(store.streamPhase.value).toBe('error')
    expect(store.sendingQuestion.value).toBe(false)
  })

  it('non-2xx JSON error surfaces safely', async () => {
    stubFetch({
      '/answers/stream': () =>
        jsonResponse(
          {
            error: {
              code: 'SESSION_BUSY',
              message: '该会话正在生成回答',
              details: {},
              retryable: false,
            },
            request_id: 'r',
          },
          409,
        ),
    })
    store.activeSessionId.value = 's1'
    store.questionDraft.value = '问题'
    await store.sendQuestion()
    expect(store.answerError.value).toBe('该会话正在生成回答')
    expect(store.streamPhase.value).toBe('error')
  })

  it('AbortError is not shown as a server error', async () => {
    stubFetch({
      '/answers/stream': () => {
        throw new DOMException('aborted', 'AbortError')
      },
    })
    store.activeSessionId.value = 's1'
    store.questionDraft.value = '问题'
    await store.sendQuestion()
    expect(store.answerError.value).toBeNull()
    expect(store.streamPhase.value).toBe('idle')
  })

  it('tracks remaining quota from meta and usage events', async () => {
    stubFetch({
      '/answers/stream': () =>
        sseResponse(
          'event: meta\nid: r:1\ndata: {"run_id":"r","replayed":false,"quota":{"limit":100,"used":1,"remaining":99,"reset_at":"2026-08-30T00:00:00+00:00"}}\n\n' +
            'event: usage\nid: r:6\ndata: {"tokens":8,"quota_remaining":99}\n\n' +
            'event: done\nid: r:7\ndata: {"status":"completed","reason":"normal"}\n\n',
        ),
      '/api/v1/sessions/s1': sessionDetail,
      '/api/v1/sessions/s1/messages?after_sequence_no=0&limit=50': emptyMessages,
    })
    store.activeSessionId.value = 's1'
    store.questionDraft.value = '问题'
    await store.sendQuestion()
    expect(store.remainingQuota.value).toBe(99)
    expect(store.quotaLimit.value).toBe(100)
  })

  it('shows quota exhausted message on 429', async () => {
    stubFetch({
      '/answers/stream': () =>
        jsonResponse(
          {
            error: {
              code: 'DAILY_QUOTA_EXCEEDED',
              message: '今日提问次数已用完',
              retryable: false,
            },
          },
          429,
        ),
    })
    store.activeSessionId.value = 's1'
    store.questionDraft.value = '问题'
    await store.sendQuestion()
    expect(store.remainingQuota.value).toBe(0)
    expect(store.answerError.value).toBe('今日提问次数已用完，请明天再试。')
    expect(store.streamPhase.value).toBe('error')
  })
})
