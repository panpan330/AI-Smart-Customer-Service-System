import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useAdminStore } from '../stores/admin'
import { useAuth } from '../stores/auth'
import AdminKnowledgeBasesView from '../views/AdminKnowledgeBasesView.vue'
import type { KnowledgeBase } from '../types'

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

function kb(id: string, name: string): KnowledgeBase {
  return {
    id,
    name,
    description: '描述',
    routing_keywords: [],
    status: 'active',
    document_count: 2,
    ready_document_count: 1,
    created_at: '2026-09-01T00:00:00.000Z',
    updated_at: '2026-09-01T00:00:00.000Z',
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

describe('AdminKnowledgeBasesView', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
    mocks.push.mockReset()
    useAuth().token.value = 'tok'
    useAdminStore().clear()
  })

  it('renders the knowledge base list', async () => {
    stubFetch({
      '/api/v1/knowledge-bases?page=1&page_size=20': () =>
        jsonResponse({
          data: { items: [kb('kb1', '售后政策库')] },
          meta: { page: 1, page_size: 20, total: 1, total_pages: 1 },
          request_id: 'r',
        }),
    })
    const wrapper = mount(AdminKnowledgeBasesView)
    await flushPromises()
    const rows = wrapper.findAll('[data-test="kb-row"]')
    expect(rows).toHaveLength(1)
    expect(rows[0].text()).toContain('售后政策库')
    expect(rows[0].text()).toContain('2')
    expect(rows[0].text()).toContain('1')
  })

  it('shows empty state', async () => {
    stubFetch({
      '/api/v1/knowledge-bases?page=1&page_size=20': () =>
        jsonResponse({
          data: { items: [] },
          meta: { page: 1, page_size: 20, total: 0, total_pages: 0 },
          request_id: 'r',
        }),
    })
    const wrapper = mount(AdminKnowledgeBasesView)
    await flushPromises()
    expect(wrapper.find('[data-test="kb-empty"]').exists()).toBe(true)
  })

  it('shows list error', async () => {
    stubFetch({
      '/api/v1/knowledge-bases?page=1&page_size=20': () =>
        jsonResponse(
          { error: { code: 'FORBIDDEN', message: '无权访问该资源', details: {}, retryable: false }, request_id: 'r' },
          403,
        ),
    })
    const wrapper = mount(AdminKnowledgeBasesView)
    await flushPromises()
    expect(wrapper.find('[data-test="kb-error"]').exists()).toBe(true)
  })

  it('creates a knowledge base and navigates to it', async () => {
    stubFetch({
      '/api/v1/knowledge-bases?page=1&page_size=20': () =>
        jsonResponse({
          data: { items: [] },
          meta: { page: 1, page_size: 20, total: 0, total_pages: 0 },
          request_id: 'r',
        }),
      '/api/v1/knowledge-bases': (_u, init) => {
        expect(JSON.parse(String(init?.body))).toEqual({
          name: '售后政策库',
          description: '规则',
          routing_keywords: ['退货', '换货'],
        })
        return jsonResponse({ data: kb('kb-new', '售后政策库'), request_id: 'r' }, 201)
      },
    })
    const wrapper = mount(AdminKnowledgeBasesView)
    await flushPromises()
    await wrapper.find('[data-test="new-kb"]').trigger('click')
    await wrapper.find('[data-test="kb-name"]').setValue('售后政策库')
    await wrapper.find('[data-test="kb-description"]').setValue('规则')
    await wrapper.find('[data-test="kb-keywords"]').setValue('退货,换货')
    await wrapper.find('[data-test="create-kb-form"]').trigger('submit')
    await flushPromises()
    expect(mocks.push).toHaveBeenCalledWith('/admin/knowledge-bases/kb-new')
  })

  it('shows create validation error', async () => {
    stubFetch({
      '/api/v1/knowledge-bases?page=1&page_size=20': () =>
        jsonResponse({
          data: { items: [] },
          meta: { page: 1, page_size: 20, total: 0, total_pages: 0 },
          request_id: 'r',
        }),
      '/api/v1/knowledge-bases': () =>
        jsonResponse(
          { error: { code: 'VALIDATION_ERROR', message: '请求参数校验失败', details: {}, retryable: false }, request_id: 'r' },
          422,
        ),
    })
    const wrapper = mount(AdminKnowledgeBasesView)
    await flushPromises()
    await wrapper.find('[data-test="new-kb"]').trigger('click')
    await wrapper.find('[data-test="kb-name"]').setValue('x')
    await wrapper.find('[data-test="kb-description"]').setValue('y')
    await wrapper.find('[data-test="create-kb-form"]').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-test="create-kb-error"]').exists()).toBe(true)
  })
})
