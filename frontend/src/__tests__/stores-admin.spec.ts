import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useAdminStore } from '../stores/admin'
import { useAuth } from '../stores/auth'
import type { KnowledgeBase } from '../types'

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

function kb(id: string, name: string, status = 'active'): KnowledgeBase {
  return {
    id,
    name,
    description: '描述',
    routing_keywords: [],
    status: status as 'active',
    document_count: 0,
    ready_document_count: 0,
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

describe('useAdminStore', () => {
  let store: ReturnType<typeof useAdminStore>

  beforeEach(() => {
    vi.unstubAllGlobals()
    useAuth().token.value = 'tok'
    store = useAdminStore()
    store.clear()
  })

  it('loadKnowledgeBases fills list and meta', async () => {
    stubFetch({
      '/api/v1/knowledge-bases?page=1&page_size=20': () =>
        jsonResponse({
          data: { items: [kb('kb1', '库一')] },
          meta: { page: 1, page_size: 20, total: 1, total_pages: 1 },
          request_id: 'r',
        }),
    })
    await store.loadKnowledgeBases(1)
    expect(store.knowledgeBases.value).toHaveLength(1)
    expect(store.kbMeta.value?.total).toBe(1)
  })

  it('createKnowledgeBase posts and refreshes', async () => {
    stubFetch({
      '/api/v1/knowledge-bases?page=1&page_size=20': () =>
        jsonResponse({
          data: { items: [] },
          meta: { page: 1, page_size: 20, total: 0, total_pages: 0 },
          request_id: 'r',
        }),
      '/api/v1/knowledge-bases': (_u, init) => {
        expect(JSON.parse(String(init?.body))).toEqual({
          name: '库',
          description: '描述',
          routing_keywords: ['a'],
        })
        return jsonResponse({ data: kb('kb9', '库'), request_id: 'r' }, 201)
      },
    })
    const created = await store.createKnowledgeBase({
      name: '库',
      description: '描述',
      routing_keywords: ['a'],
    })
    expect(created.id).toBe('kb9')
  })

  it('uploadDocumentToKb shows 202 processing and refreshes docs', async () => {
    stubFetch({
      '/api/v1/knowledge-bases/kb1/documents?page=1&page_size=20': () =>
        jsonResponse({
          data: {
            items: [
              {
                id: 'd1',
                name: 'a.txt',
                file_type: 'txt',
                file_size: 3,
                status: 'processing',
                chunk_count: 0,
                uploaded_at: '2026-09-01T00:00:00.000Z',
                indexed_at: null,
              },
            ],
          },
          meta: { page: 1, page_size: 20, total: 1, total_pages: 1 },
          request_id: 'r',
        }),
      '/api/v1/knowledge-bases/kb1/documents': (_u, init) => {
        expect(init?.body).toBeInstanceOf(FormData)
        return jsonResponse(
          {
            data: {
              document: {
                id: 'd1',
                knowledge_base_id: 'kb1',
                name: 'a.txt',
                file_type: 'txt',
                file_size: 3,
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
    const file = new File(['abc'], 'a.txt', { type: 'text/plain' })
    const resp = await store.uploadDocumentToKb('kb1', file)
    expect(resp.document.status).toBe('processing')
    expect(store.documents.value).toHaveLength(1)
    expect(store.documents.value[0].status).toBe('processing')
  })

  it('deleteDoc 204 removes from list', async () => {
    stubFetch({
      '/api/v1/documents/d1': () => noBodyResponse(),
    })
    store.documents.value = [
      {
        id: 'd1',
        name: 'a.txt',
        file_type: 'txt',
        file_size: 3,
        status: 'processing',
        chunk_count: 0,
        uploaded_at: '2026-09-01T00:00:00.000Z',
        indexed_at: null,
      },
    ]
    await store.deleteDoc('kb1', 'd1')
    expect(store.documents.value).toHaveLength(0)
  })

  it('retryDoc posts retry and refreshes', async () => {
    stubFetch({
      '/api/v1/documents/d1/retry': () =>
        jsonResponse(
          {
            data: {
              document: { id: 'd1', status: 'processing' },
              job: { id: 'j2', operation: 'index', status: 'pending' },
            },
            request_id: 'r',
          },
          202,
        ),
      '/api/v1/knowledge-bases/kb1/documents?page=1&page_size=20': () =>
        jsonResponse({
          data: { items: [] },
          meta: { page: 1, page_size: 20, total: 0, total_pages: 0 },
          request_id: 'r',
        }),
    })
    await store.retryDoc('kb1', 'd1')
    expect(store.documents.value).toEqual([])
  })

  it('clear resets all admin state', async () => {
    store.knowledgeBases.value = [kb('kb1', 'x')]
    store.clear()
    expect(store.knowledgeBases.value).toEqual([])
    expect(store.activeKnowledgeBase.value).toBeNull()
    expect(store.documents.value).toEqual([])
  })

  // ---- 陈旧响应防护（REASONIX_v0.4.0 第 12 节第 11 项）----

  function deferred() {
    let resolve!: (r: Response) => void
    let reject!: (e: unknown) => void
    const promise = new Promise<Response>((res, rej) => {
      resolve = res
      reject = rej
    })
    return { promise, resolve, reject }
  }

  function listEnvelope(items: unknown[]) {
    return jsonResponse({
      data: { items },
      meta: { page: 1, page_size: 20, total: items.length, total_pages: 1 },
      request_id: 'r',
    })
  }

  it('clear/logout 后旧请求完成不会重新填充状态', async () => {
    const d = deferred()
    vi.stubGlobal('fetch', vi.fn(() => d.promise))
    const pending = store.loadKnowledgeBases(1)
    store.clear() // 取消 + 清空（模拟退出登录）
    // 旧响应在 clear 之后完成（abort 与响应完成的竞争）
    d.resolve(listEnvelope([kb('kb1', '旧账号库')]))
    await pending
    expect(store.knowledgeBases.value).toEqual([])
    expect(store.kbError.value).toBeNull()
  })

  it('用户/路由切换后旧响应不覆盖新响应', async () => {
    const d1 = deferred()
    const d2 = deferred()
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockImplementationOnce(() => d1.promise)
        .mockImplementationOnce(() => d2.promise),
    )
    const p1 = store.loadKnowledgeBases(1)
    const p2 = store.loadKnowledgeBases(1) // 同类新请求，取消旧请求
    d2.resolve(listEnvelope([kb('kb2', '新路由库')]))
    await p2
    expect(store.knowledgeBases.value.map((k) => k.name)).toEqual(['新路由库'])
    // 旧响应晚到，必须被丢弃
    d1.resolve(listEnvelope([kb('kb1', '旧路由库')]))
    await p1
    expect(store.knowledgeBases.value.map((k) => k.name)).toEqual(['新路由库'])
  })

  it('被取消的请求不显示错误', async () => {
    const d = deferred()
    vi.stubGlobal('fetch', vi.fn(() => d.promise))
    const pending = store.loadKnowledgeBases(1)
    store.clear()
    d.reject(new DOMException('Aborted', 'AbortError'))
    await pending
    expect(store.kbError.value).toBeNull()
    expect(store.kbLoading.value).toBe(false)
  })

  it('后发请求的结果保持有效（旧请求 finally 不清新请求 loading）', async () => {
    const d1 = deferred()
    const d2 = deferred()
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockImplementationOnce(() => d1.promise)
        .mockImplementationOnce(() => d2.promise),
    )
    const p1 = store.loadKnowledgeBases(1)
    const p2 = store.loadKnowledgeBases(1)
    d1.reject(new DOMException('Aborted', 'AbortError'))
    await p1
    expect(store.kbLoading.value).toBe(true) // 新请求仍在加载，不被旧 finally 清除
    d2.resolve(listEnvelope([kb('kb1', '最新库')]))
    await p2
    expect(store.kbLoading.value).toBe(false)
    expect(store.knowledgeBases.value.map((k) => k.name)).toEqual(['最新库'])
  })

  it('保存响应在 clear 后不写回当前状态也不写错误', async () => {
    const d = deferred()
    vi.stubGlobal('fetch', vi.fn(() => d.promise))
    const pending = store.saveKnowledgeBase('kb1', {
      name: '新名',
      description: '',
      routing_keywords: [],
      status: 'active',
    })
    store.clear()
    d.resolve(jsonResponse({ data: kb('kb1', '新名'), request_id: 'r' }))
    await expect(pending).rejects.toThrow()
    expect(store.activeKnowledgeBase.value).toBeNull()
    expect(store.saveKbError.value).toBeNull()
  })
})
