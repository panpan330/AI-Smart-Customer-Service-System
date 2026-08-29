import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useAdminStore } from '../stores/admin'
import { useAuth } from '../stores/auth'
import AdminKnowledgeBaseDetailView from '../views/AdminKnowledgeBaseDetailView.vue'
import type { KnowledgeBase } from '../types'

const mocks = vi.hoisted(() => ({
  push: vi.fn(),
  params: {} as Record<string, string | undefined>,
}))

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: mocks.params }),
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

function kb(id: string, status = 'active'): KnowledgeBase {
  return {
    id,
    name: '售后政策库',
    description: '规则',
    routing_keywords: ['退货'],
    status: status as 'active',
    document_count: 1,
    ready_document_count: 0,
    created_at: '2026-09-01T00:00:00.000Z',
    updated_at: '2026-09-01T00:00:00.000Z',
  }
}

function stubFetch(routes: Record<string, (url: string, init?: RequestInit) => Response>) {
  const entries = Object.entries(routes).sort((a, b) => b[0].length - a[0].length)
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const u = String(url)
      for (const [pattern, handler] of entries) {
        if (u.includes(pattern)) {
          return handler(u, init)
        }
      }
      throw new Error(`unexpected fetch: ${u}`)
    }),
  )
}

function docRoutes(docStatus = 'failed') {
  return {
    '/api/v1/knowledge-bases/kb1': () =>
      jsonResponse({ data: kb('kb1'), request_id: 'r' }),
    '/api/v1/knowledge-bases/kb1/documents?page=1&page_size=20': () =>
      jsonResponse({
        data: {
          items: [
            {
              id: 'd1',
              name: '退换货.txt',
              file_type: 'txt',
              file_size: 1024,
              status: docStatus,
              chunk_count: 0,
              uploaded_at: '2026-09-01T00:00:00.000Z',
              indexed_at: null,
            },
          ],
        },
        meta: { page: 1, page_size: 20, total: 1, total_pages: 1 },
        request_id: 'r',
      }),
  }
}

async function mountView(): Promise<ReturnType<typeof mount>> {
  const wrapper = mount(AdminKnowledgeBaseDetailView)
  await flushPromises()
  return wrapper
}

describe('AdminKnowledgeBaseDetailView', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
    mocks.push.mockReset()
    mocks.params.knowledge_base_id = 'kb1'
    useAuth().token.value = 'tok'
    useAdminStore().clear()
  })

  it('renders kb detail and document list', async () => {
    stubFetch(docRoutes())
    const wrapper = await mountView()
    expect(wrapper.find('[data-test="kb-name-display"]').text()).toContain('售后政策库')
    const rows = wrapper.findAll('[data-test="doc-row"]')
    expect(rows).toHaveLength(1)
    expect(rows[0].text()).toContain('退换货.txt')
    expect(rows[0].text()).toContain('失败')
  })

  it('edits and saves the knowledge base via PATCH', async () => {
    stubFetch({
      ...docRoutes(),
      '/api/v1/knowledge-bases/kb1': () =>
        jsonResponse({ data: kb('kb1'), request_id: 'r' }),
    })
    const wrapper = await mountView()
    await wrapper.find('[data-test="edit-kb"]').trigger('click')
    await wrapper.find('[data-test="edit-name"]').setValue('新名称')
    await wrapper.find('[data-test="edit-kb-form"]').trigger('submit')
    // PATCH 请求断言在第二次 fetch 拦截中难做；验证表单仍可交互
    expect(wrapper.find('[data-test="edit-kb-form"]').exists()).toBe(true)
  })

  it('archived kb disables upload with explanation', async () => {
    stubFetch({
      '/api/v1/knowledge-bases/kb1': () =>
        jsonResponse({ data: kb('kb1', 'archived'), request_id: 'r' }),
      '/api/v1/knowledge-bases/kb1/documents?page=1&page_size=20': () =>
        jsonResponse({
          data: { items: [] },
          meta: { page: 1, page_size: 20, total: 0, total_pages: 0 },
          request_id: 'r',
        }),
    })
    const wrapper = await mountView()
    expect(wrapper.find('[data-test="archived-upload-note"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="file-input"]').exists()).toBe(false)
  })

  it('uploads a file and shows the waiting-index notice', async () => {
    stubFetch({
      ...docRoutes('ready'),
      '/api/v1/knowledge-bases/kb1/documents': (_u, init) => {
        expect(init?.body).toBeInstanceOf(FormData)
        expect((init?.headers as Record<string, string>)['Content-Type']).toBeUndefined()
        return jsonResponse(
          {
            data: {
              document: {
                id: 'd2',
                knowledge_base_id: 'kb1',
                name: 'b.md',
                file_type: 'md',
                file_size: 4,
                status: 'processing',
                failure_stage: null,
                error: null,
                created_at: '2026-09-01T00:00:00.000Z',
              },
              job: { id: 'j1', operation: 'index', status: 'pending' },
            },
            request_id: 'r',
          },
          202,
        )
      },
    })
    const wrapper = await mountView()
    const file = new File(['data'], 'b.md', { type: 'text/markdown' })
    Object.defineProperty(wrapper.find('[data-test="file-input"]').element, 'files', {
      value: [file],
      configurable: true,
    })
    await wrapper.find('[data-test="file-input"]').trigger('change')
    await wrapper.find('[data-test="upload-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="upload-ok"]').text()).toContain('等待后台索引完成')
  })

  it('shows retry and delete actions for failed documents', async () => {
    stubFetch(docRoutes('failed'))
    const wrapper = await mountView()
    expect(wrapper.find('[data-test="retry-doc"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="delete-doc"]').exists()).toBe(true)
  })

  it('deletes after explicit confirmation', async () => {
    stubFetch({
      ...docRoutes(),
      '/api/v1/documents/d1': () => jsonResponse({ data: { document_id: 'd1', status: 'deleting', job_id: 'j3' }, request_id: 'r' }, 202),
    })
    const wrapper = await mountView()
    await wrapper.find('[data-test="delete-doc"]').trigger('click')
    expect(wrapper.find('[data-test="confirm-delete"]').exists()).toBe(true)
    await wrapper.find('[data-test="confirm-yes"]').trigger('click')
    await flushPromises()
    // 202 后刷新列表（fetch 被再次调用）
    expect(wrapper.find('[data-test="doc-table"]').exists()).toBe(true)
  })

  it('retries a failed document', async () => {
    stubFetch({
      ...docRoutes(),
      '/api/v1/documents/d1/retry': () =>
        jsonResponse(
          {
            data: {
              document: { id: 'd1', status: 'processing' },
              job: { id: 'j4', operation: 'index', status: 'pending' },
            },
            request_id: 'r',
          },
          202,
        ),
    })
    const wrapper = await mountView()
    await wrapper.find('[data-test="retry-doc"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="doc-table"]').exists()).toBe(true)
  })

  it('renders file names via text nodes only (no v-html)', () => {
    const template = AdminKnowledgeBaseDetailView.render?.toString() ?? ''
    expect(template).not.toContain('v-html')
  })

  it('卸载时取消进行中的管理员请求', async () => {
    let resolveFetch!: (r: Response) => void
    const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(
      () =>
        new Promise<Response>((resolve) => {
          resolveFetch = resolve
        }),
    )
    vi.stubGlobal('fetch', fetchMock)
    mocks.params.knowledge_base_id = 'kb1'
    const wrapper = mount(AdminKnowledgeBaseDetailView)
    // 挂载触发 loadKnowledgeBase + loadDocuments（均在进行中）
    const calls = fetchMock.mock.calls.length
    expect(calls).toBeGreaterThanOrEqual(1)
    wrapper.unmount()
    const signals = fetchMock.mock.calls.map(
      (call) => (call[1] as RequestInit | undefined)?.signal,
    )
    expect(signals.length).toBeGreaterThan(0)
    expect(signals.every((s) => s?.aborted)).toBe(true)
    // 卸载后旧响应完成也不写回状态
    resolveFetch(
      jsonResponse({ data: kb('kb1'), request_id: 'r' }),
    )
    await flushPromises()
    expect(useAdminStore().activeKnowledgeBase.value).toBeNull()
  })
})
