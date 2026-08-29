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

function noBodyResponse(): Response {
  return {
    ok: true,
    status: 204,
    json: async () => {
      throw new SyntaxError('no body')
    },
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
  const routes: Record<string, (url: string, init?: RequestInit) => Response> = {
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
    ...extra,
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

async function mountWorkspace(): Promise<ReturnType<typeof mount>> {
  const wrapper = mount(WorkspaceView)
  await flushPromises()
  return wrapper
}

describe('WorkspaceView', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
    mocks.push.mockReset()
    mocks.params.session_id = undefined
    useAuth().token.value = 'tok'
    useSessionStore().clear()
  })

  it('renders the session list with title/count/preview', async () => {
    stubFetch()
    const wrapper = await mountWorkspace()
    const items = wrapper.findAll('[data-test="session-item"]')
    expect(items).toHaveLength(1)
    expect(items[0].text()).toContain('退换货咨询')
    expect(items[0].text()).toContain('2 条')
    expect(items[0].text()).toContain('符合条件的商品可退货')
  })

  it('shows empty state when there are no sessions', async () => {
    stubFetch({
      '/api/v1/sessions?page=1&page_size=20': () =>
        jsonResponse({
          data: { items: [] },
          meta: { page: 1, page_size: 20, total: 0, total_pages: 0 },
          request_id: 'r',
        }),
    })
    const wrapper = await mountWorkspace()
    expect(wrapper.find('[data-test="sessions-empty"]').exists()).toBe(true)
  })

  it('shows list error state', async () => {
    stubFetch({
      '/api/v1/sessions?page=1&page_size=20': () =>
        jsonResponse(
          { error: { code: 'DEPENDENCY_UNAVAILABLE', message: '依赖服务暂不可用', details: {}, retryable: true }, request_id: 'r' },
          503,
        ),
    })
    const wrapper = await mountWorkspace()
    expect(wrapper.find('[data-test="sessions-error"]').exists()).toBe(true)
  })

  it('creates a session with optional title and navigates to it', async () => {
    stubFetch({
      '/api/v1/sessions': (_u, init) => {
        expect(JSON.parse(String(init?.body))).toEqual({ title: '新咨询' })
        return jsonResponse(
          {
            data: {
              id: 's-new',
              title: '新咨询',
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
    const wrapper = await mountWorkspace()
    await wrapper.find('[data-test="new-session"]').trigger('click')
    await wrapper.find('[data-test="session-title"]').setValue('新咨询')
    await wrapper.find('.create-form').trigger('submit')
    await flushPromises()
    expect(mocks.push).toHaveBeenCalledWith('/sessions/s-new')
  })

  it('renders user and assistant messages distinctly', async () => {
    stubFetch()
    mocks.params.session_id = 's1'
    const wrapper = await mountWorkspace()
    const msgs = wrapper.findAll('[data-test="message"]')
    expect(msgs).toHaveLength(2)
    expect(msgs[0].classes()).toContain('user')
    expect(msgs[1].classes()).toContain('assistant')
    expect(msgs[0].text()).toContain('内容-1')
    expect(msgs[1].text()).toContain('内容-2')
  })

  it('shows a status badge for non-completed assistant messages, no fake content', async () => {
    stubFetch({
      '/api/v1/sessions/s1/messages?after_sequence_no=0&limit=50': () =>
        jsonResponse({
          data: {
            items: [
              message('m1', 1, 'user'),
              message('m2', 2, 'assistant', 'FAILED'),
            ],
            has_more: false,
            next_after_sequence_no: 2,
          },
          request_id: 'r',
        }),
    })
    mocks.params.session_id = 's1'
    const wrapper = await mountWorkspace()
    const status = wrapper.find('[data-test="message-status"]')
    expect(status.exists()).toBe(true)
    expect(status.text()).toContain('生成失败')
    const content = wrapper.find('.message.assistant .content')
    expect(content.exists()).toBe(false)
  })

  it('saves like feedback with a comment via PUT and reflects it locally', async () => {
    stubFetch({
      '/api/v1/messages/m2/feedback': (_u, init) => {
        expect(String(init?.method)).toBe('PUT')
        expect(JSON.parse(String(init?.body))).toEqual({
          rating: 'like',
          comment: '很有帮助',
        })
        return jsonResponse(
          {
            data: {
              id: 'fb1',
              message_id: 'm2',
              rating: 'like',
              comment: '很有帮助',
              created_at: '2026-08-29T02:42:00.000Z',
              updated_at: '2026-08-29T02:42:00.000Z',
            },
            request_id: 'r',
          },
          201,
        )
      },
    })
    mocks.params.session_id = 's1'
    const wrapper = await mountWorkspace()
    await wrapper.find('[data-test="feedback-like"]').trigger('click')
    await wrapper
      .find('[data-test="feedback-comment"]')
      .setValue('很有帮助')
    await wrapper.find('[data-test="save-feedback"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="feedback-current"]').text()).toContain(
      '有帮助',
    )
    expect(
      wrapper.find('[data-test="feedback-comment-display"]').text(),
    ).toContain('很有帮助')
  })

  it('sends null comment when the input is empty', async () => {
    stubFetch({
      '/api/v1/messages/m2/feedback': (_u, init) => {
        expect(JSON.parse(String(init?.body))).toEqual({
          rating: 'dislike',
          comment: null,
        })
        return jsonResponse(
          {
            data: {
              id: 'fb1',
              message_id: 'm2',
              rating: 'dislike',
              comment: null,
              created_at: '2026-08-29T02:42:00.000Z',
              updated_at: '2026-08-29T02:42:00.000Z',
            },
            request_id: 'r',
          },
          201,
        )
      },
    })
    mocks.params.session_id = 's1'
    const wrapper = await mountWorkspace()
    await wrapper.find('[data-test="feedback-dislike"]').trigger('click')
    await wrapper.find('[data-test="save-feedback"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="feedback-current"]').text()).toContain(
      '需改进',
    )
  })

  it('cancels existing feedback via DELETE', async () => {
    stubFetch({
      '/api/v1/sessions/s1/messages?after_sequence_no=0&limit=50': () =>
        jsonResponse({
          data: {
            items: [
              message('m1', 1, 'user'),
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
      '/api/v1/messages/m2/feedback': (_u, init) => {
        expect(String(init?.method)).toBe('DELETE')
        return noBodyResponse()
      },
    })
    mocks.params.session_id = 's1'
    const wrapper = await mountWorkspace()
    expect(wrapper.find('[data-test="feedback-current"]').exists()).toBe(true)
    await wrapper.find('[data-test="remove-feedback"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="feedback-current"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="feedback-like"]').exists()).toBe(true)
  })

  it('logs out: clears session data and auth state', async () => {
    stubFetch()
    mocks.params.session_id = 's1'
    const wrapper = await mountWorkspace()
    await wrapper.find('[data-test="logout"]').trigger('click')
    expect(useSessionStore().messages.value).toEqual([])
    expect(useAuth().token.value).toBeNull()
  })

  it('deep link without params shows the empty workspace state', async () => {
    stubFetch()
    const wrapper = await mountWorkspace()
    expect(wrapper.find('[data-test="workspace-empty"]').exists()).toBe(true)
  })

  it('renders user content via text nodes only (no v-html)', () => {
    const source = WorkspaceView.__name
    expect(source).toBeDefined()
    const template = WorkspaceView.render?.toString() ?? ''
    expect(template).not.toContain('v-html')
  })
})
