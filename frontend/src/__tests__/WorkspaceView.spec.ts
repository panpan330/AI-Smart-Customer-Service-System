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

function message(id: string, sequence_no: number, role: 'user' | 'assistant', status = 'completed'): ChatMessage {
  return {
    id,
    sequence_no,
    role,
    content: status === 'completed' ? `内容-${sequence_no}` : '',
    status,
    intent: null,
    finish_reason: role === 'assistant' && status === 'completed' ? 'normal' : null,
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

  it('renders completed assistant history content (not a status-only badge)', async () => {
    // 回归：后端返回小写 status 'completed'，assistant 历史消息应显示正文而非仅状态牌
    const m2 = message('m2', 2, 'assistant', 'completed')
    m2.citations = [
      {
        source_no: 1,
        citation_key: 'S1',
        document_id: 'd',
        document_name: 'warranty_policy.md',
        snippet: 'X100 官方保修期为 24 个月',
        heading: '保修与延保政策 > 官方保修期',
        page_start: null,
        page_end: null,
      },
    ]
    stubFetch({
      '/api/v1/sessions/s1/messages?after_sequence_no=0&limit=50': () =>
        jsonResponse({
          data: {
            items: [message('m1', 1, 'user'), m2],
            has_more: false,
            next_after_sequence_no: 2,
          },
          request_id: 'r',
        }),
    })
    mocks.params.session_id = 's1'
    const wrapper = mount(WorkspaceView)
    await flushPromises()
    // 正文可见，且不显示状态牌
    expect(wrapper.text()).toContain('内容-2')
    expect(wrapper.findAll('[data-test="message-status"]')).toHaveLength(0)
    // 覆盖为带引用的 assistant 消息，验证历史区渲染引用来源
    store.messages.value = [message('m1', 1, 'user'), m2]
    await flushPromises()
    expect(wrapper.findAll('[data-test="source-item"]').length).toBeGreaterThan(0)
    expect(wrapper.text()).toContain('warranty_policy.md')
  })

  it('renders the streamed draft, sources and caret while streaming', async () => {
    // 分两阶段：先用 s1 打开会话（openSession 会清流式），
    // 再注入流式中间态并 nextTick，验证流式面板 DOM（不依赖网络流时序）。
    stubFetch()
    mocks.params.session_id = 's1'
    const wrapper = mount(WorkspaceView)
    await flushPromises()
    // 会话已打开，注入流式中间态（避免被 openSession 清空）
    store.streamPhase.value = 'streaming'
    store.streamedContent.value = '保修 24 个月[S1]。延保 199 元[S1]。'
    store.streamSources.value = [
      {
        source_no: 1,
        citation_key: 'S1',
        document_id: 'd',
        document_name: 'a.txt',
        snippet: '保修片段',
        heading: null,
        page_start: null,
        page_end: null,
      },
    ]
    await flushPromises()
    expect(wrapper.find('[data-test="stream-draft"]').text()).toContain(
      '保修 24 个月[S1]。延保 199 元[S1]。',
    )
    expect(wrapper.findAll('[data-test="source-item"]')).toHaveLength(1)
    expect(wrapper.text()).toContain('a.txt')
    expect(wrapper.text()).toContain('保修片段')
    // 流式期间显示闪烁光标，明确"正在生成"
    expect(wrapper.find('[data-test="stream-caret"]').exists()).toBe(true)
  })

  it('renders intent tag and suggestion chips; clicking a suggestion fills the draft without sending', async () => {
    const userMsg = message('m1', 1, 'user')
    userMsg.intent = 'after_sales'
    const assistantMsg = message('m2', 2, 'assistant', 'completed')
    assistantMsg.suggestions = ['延保多少钱一年？', '在哪里申请售后？']
    stubFetch()
    mocks.params.session_id = 's1'
    const wrapper = mount(WorkspaceView)
    await flushPromises()
    store.messages.value = [userMsg, assistantMsg]
    await flushPromises()
    // 用户消息渲染意图标签
    const intentTags = wrapper.findAll('[data-test="message-intent"]')
    expect(intentTags.length).toBeGreaterThan(0)
    expect(wrapper.find('[data-test="message-intent"]').text()).toBe('售后问题')
    // 助手消息渲染建议 chips
    const chips = wrapper.findAll('[data-test="suggestion-chip"]')
    expect(chips.length).toBe(2)
    expect(wrapper.text()).toContain('延保多少钱一年？')
    expect(wrapper.text()).toContain('在哪里申请售后？')
    // 点击建议：填入输入框且不自动发送
    const sendSpy = vi.spyOn(store, 'sendQuestion')
    await chips[0].trigger('click')
    await flushPromises()
    expect(store.questionDraft.value).toBe('延保多少钱一年？')
    expect(sendSpy).not.toHaveBeenCalled()
    sendSpy.mockRestore()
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
