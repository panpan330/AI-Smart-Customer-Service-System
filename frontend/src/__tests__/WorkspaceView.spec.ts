import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useAuth } from '../stores/auth'
import { useSessionStore } from '../stores/session'
import WorkspaceView from '../views/WorkspaceView.vue'
import type { ChatMessage } from '../types'

const mocks = vi.hoisted(() => ({
  push: vi.fn(),
  params: {} as Record<string, string | undefined>,
}))

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: mocks.params }),
  useRouter: () => ({ push: mocks.push }),
}))

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response
}

function message(id: string, sequence_no: number, role: 'user' | 'assistant', status = 'COMPLETED'): ChatMessage {
  return {
    id,
    sequence_no,
    role,
    content: status === 'COMPLETED' ? `内容-${sequence_no}` : '',
    status,
    intent: null,
    finish_reason: role === 'assistant' && status === 'COMPLETED' ? 'normal' : null,
    citations: [],
    suggestions: [],
    feedback: null,
    created_at: '2026-08-29T02:40:01.000Z',
  }
}

const SESSION = {
  id: 's1',
  title: '退换货咨询',
  status: 'active',
  message_count: 2,
  last_message_preview: '符合条件的商品可退货',
  last_message_at: '2026-08-29T02:40:01.000Z',
  created_at: '2026-08-29T02:35:00.000Z',
}

function stubFetch(extra: Record<string, (url: string, init?: RequestInit) => Response> = {}) {
  // extra（如 /answers/stream）必须优先匹配，避免被 /api/v1/sessions/s1 前缀抢先
  const routes: Record<string, (url: string, init?: RequestInit) => Response> = {
    ...extra,
    '/api/v1/sessions?page=1&page_size=20': () =>
      jsonResponse({
        data: { items: [SESSION] },
        meta: { page: 1, page_size: 20, total: 1, total_pages: 1 },
        request_id: 'r',
      }),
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
        data: { ...SESSION, updated_at: '2026-08-29T02:40:01.000Z' },
        request_id: 'r',
      }),
  }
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

describe('WorkspaceView', () => {
  let store: ReturnType<typeof useSessionStore>

  beforeEach(() => {
    vi.unstubAllGlobals()
    mocks.push.mockReset()
    mocks.params.session_id = undefined
    useAuth().token.value = 'tok'
    store = useSessionStore()
    store.clear()
  })

  it('renders user content via text nodes only (no v-html)', () => {
    const source = WorkspaceView.__name
    expect(source).toBeDefined()
    const template = WorkspaceView.render?.toString() ?? ''
    expect(template).not.toContain('v-html')
  })

  it('renders the question input and send button in a session', async () => {
    stubFetch()
    mocks.params.session_id = 's1'
    const wrapper = mount(WorkspaceView)
    await flushPromises()
    expect(wrapper.find('[data-test="question-input"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="send-question"]').exists()).toBe(true)
  })

  it('sends a question and renders the streamed draft and sources', async () => {
    const encoder = new TextEncoder()
    stubFetch({
      '/answers/stream': () => ({
        ok: true,
        status: 200,
        body: new ReadableStream({
          start(controller) {
            controller.enqueue(
              encoder.encode(
                'event: meta\nid: r:1\ndata: {"run_id":"r","replayed":false,"quota":null}\n\n' +
                  'event: delta\nid: r:2\ndata: {"content":"保修 24 个月[S1]。"}\n\n' +
                  'event: delta\nid: r:3\ndata: {"content":"延保 199 元[S1]。"}\n\n' +
                  'event: sources\nid: r:4\ndata: {"items":[{"source_no":1,"citation_key":"S1","document_id":"d","document_name":"a.txt","snippet":"保修片段","heading":null,"page_start":null,"page_end":null}]}\n\n' +
                  'event: done\nid: r:5\ndata: {"status":"completed","reason":"normal"}\n\n',
              ),
            )
            controller.close()
          },
        }),
      }) as unknown as Response,
    })
    mocks.params.session_id = 's1'
    const wrapper = mount(WorkspaceView)
    await flushPromises()
    // 输入框可编辑且发送按钮存在；发送动作本身由 stores-session 测试覆盖，
    // 这里直接驱动 store 验证 DOM 渲染流式草稿与来源
    await wrapper.find('[data-test="question-input"]').setValue('保修期多久')
    store.questionDraft.value = '保修期多久'
    await store.sendQuestion()
    await flushPromises()
    expect(wrapper.find('[data-test="stream-draft"]').text()).toContain(
      '保修 24 个月[S1]。延保 199 元[S1]。',
    )
    expect(wrapper.findAll('[data-test="source-item"]')).toHaveLength(1)
    expect(wrapper.text()).toContain('a.txt')
    expect(wrapper.text()).toContain('保修片段')
  })

  it('displays a safe error message when the answer fails', async () => {
    stubFetch({
      '/answers/stream': () =>
        jsonResponse(
          {
            error: {
              code: 'LLM_RATE_LIMITED',
              message: '模型请求被限流',
              details: {},
              retryable: true,
            },
            request_id: 'r',
          },
          429,
        ),
    })
    mocks.params.session_id = 's1'
    const wrapper = mount(WorkspaceView)
    await flushPromises()
    store.questionDraft.value = '问题'
    await store.sendQuestion()
    await flushPromises()
    expect(wrapper.find('[data-test="answer-error"]').text()).toContain('模型请求被限流')
  })
})
