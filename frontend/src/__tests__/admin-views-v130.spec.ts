import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

import { useAuth } from '../stores/auth'
import AdminFeedbackView from '../views/AdminFeedbackView.vue'
import AdminMetricsView from '../views/AdminMetricsView.vue'
import AdminSessionsView from '../views/AdminSessionsView.vue'

const mocks = vi.hoisted(() => ({
  push: vi.fn(),
}))

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: mocks.push }),
  RouterLink: {
    props: ['to'],
    template: '<a><slot /></a>',
  },
}))

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response
}

function stubFetch(routes: Record<string, (url: string) => Response>) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      const u = String(url)
      for (const [pattern, handler] of Object.entries(routes)) {
        if (u.includes(pattern)) {
          return handler(u)
        }
      }
      throw new Error(`unexpected fetch: ${u}`)
    }),
  )
}

beforeEach(() => {
  vi.unstubAllGlobals()
  vi.clearAllMocks()
  useAuth().token.value = 'tok'
})

describe('admin console empty / error states', () => {
  it('sessions shows empty state', async () => {
    stubFetch({
      '/api/v1/admin/sessions': () =>
        jsonResponse({
          data: { items: [] },
          meta: { page: 1, page_size: 20, total: 0, total_pages: 0 },
          request_id: 'r',
        }),
    })
    const wrapper = mount(AdminSessionsView)
    await flushPromises()
    expect(wrapper.find('[data-test="sessions-empty"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="session-row"]').exists()).toBe(false)
  })

  it('sessions shows error state', async () => {
    stubFetch({
      '/api/v1/admin/sessions': () =>
        jsonResponse({ error: { code: 'FORBIDDEN', message: '无权访问', retryable: false } }, 403),
    })
    const wrapper = mount(AdminSessionsView)
    await flushPromises()
    expect(wrapper.find('[data-test="sessions-error"]').exists()).toBe(true)
  })

  it('feedback shows empty state', async () => {
    stubFetch({
      '/api/v1/admin/feedback': () =>
        jsonResponse({
          data: { items: [] },
          meta: { page: 1, page_size: 20, total: 0, total_pages: 0 },
          request_id: 'r',
        }),
    })
    const wrapper = mount(AdminFeedbackView)
    await flushPromises()
    expect(wrapper.find('[data-test="feedback-empty"]').exists()).toBe(true)
  })

  it('metrics shows overview and empty chart', async () => {
    stubFetch({
      '/api/v1/admin/metrics/overview': () =>
        jsonResponse({
          data: {
            accepted_questions: 0,
            completed_answers: 0,
            fallback_answers: 0,
            failed_answers: 0,
            fallback_rate: 0,
            positive_feedback: 0,
            negative_feedback: 0,
            average_first_token_latency_ms: 0,
          },
          request_id: 'r',
        }),
      '/api/v1/admin/metrics/questions/daily': () =>
        jsonResponse({
          data: { timezone: 'Asia/Shanghai', items: [] },
          request_id: 'r',
        }),
    })
    const wrapper = mount(AdminMetricsView)
    await flushPromises()
    expect(wrapper.find('[data-test="metric-accepted"]').text()).toBe('0')
    expect(wrapper.find('[data-test="chart-empty"]').exists()).toBe(true)
  })
})
