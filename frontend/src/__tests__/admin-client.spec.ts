import { beforeEach, describe, expect, it, vi } from 'vitest'

import {
  createKnowledgeBase,
  deleteDocument,
  listDocuments,
  listKnowledgeBases,
  retryDocument,
  updateKnowledgeBase,
  uploadDocument,
} from '../api/client'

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

describe('admin client', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
  })

  it('listKnowledgeBases keeps envelope with meta', async () => {
    const fetchMock = vi.fn(async (url: string) => {
      expect(String(url)).toContain('/api/v1/knowledge-bases?page=2&page_size=20')
      return jsonResponse({
        data: { items: [] },
        meta: { page: 2, page_size: 20, total: 0, total_pages: 0 },
        request_id: 'r',
      })
    })
    vi.stubGlobal('fetch', fetchMock)
    const envelope = await listKnowledgeBases({ page: 2, page_size: 20 }, 'tok')
    expect(envelope.meta.total).toBe(0)
    expect(envelope.data.items).toEqual([])
  })

  it('uploadDocument uses FormData without manual Content-Type', async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      const headers = init?.headers as Record<string, string>
      expect(headers.Authorization).toBe('Bearer tok')
      expect(headers['Content-Type']).toBeUndefined() // 浏览器自动 multipart boundary
      expect(init?.body).toBeInstanceOf(FormData)
      expect(String(init?.method)).toBe('POST')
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
    })
    vi.stubGlobal('fetch', fetchMock)
    const file = new File(['abc'], 'a.txt', { type: 'text/plain' })
    const resp = await uploadDocument('kb1', file, 'tok')
    expect(resp.document.status).toBe('processing')
    expect(resp.job.status).toBe('pending')
  })

  it('updateKnowledgeBase sends PATCH', async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      expect(String(init?.method)).toBe('PATCH')
      expect(JSON.parse(String(init?.body))).toEqual({ status: 'archived' })
      return jsonResponse({
        data: { id: 'kb1', status: 'archived' },
        request_id: 'r',
      })
    })
    vi.stubGlobal('fetch', fetchMock)
    const kb = await updateKnowledgeBase('kb1', { status: 'archived' }, 'tok')
    expect(kb.status).toBe('archived')
  })

  it('createKnowledgeBase posts JSON', async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      expect(JSON.parse(String(init?.body))).toEqual({
        name: '库',
        description: '描述',
        routing_keywords: ['a'],
      })
      return jsonResponse(
        { data: { id: 'kb1', name: '库' }, request_id: 'r' },
        201,
      )
    })
    vi.stubGlobal('fetch', fetchMock)
    const kb = await createKnowledgeBase(
      { name: '库', description: '描述', routing_keywords: ['a'] },
      'tok',
    )
    expect(kb.id).toBe('kb1')
  })

  it('listDocuments builds query', async () => {
    const fetchMock = vi.fn(async (url: string) => {
      expect(String(url)).toContain(
        '/api/v1/knowledge-bases/kb1/documents?page=1&page_size=20&status=processing',
      )
      return jsonResponse({
        data: { items: [] },
        meta: { page: 1, page_size: 20, total: 0, total_pages: 0 },
        request_id: 'r',
      })
    })
    vi.stubGlobal('fetch', fetchMock)
    const env = await listDocuments('kb1', { page: 1, page_size: 20, status: 'processing' }, 'tok')
    expect(env.data.items).toEqual([])
  })

  it('retryDocument POSTs 202', async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      expect(String(init?.method)).toBe('POST')
      return jsonResponse(
        {
          data: {
            document: { id: 'd1', status: 'processing' },
            job: { id: 'j2', operation: 'index', status: 'pending' },
          },
          request_id: 'r',
        },
        202,
      )
    })
    vi.stubGlobal('fetch', fetchMock)
    const resp = await retryDocument('d1', 'tok')
    expect(resp.job.status).toBe('pending')
  })

  it('deleteDocument resolves null on 204 and data on 202', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => noBodyResponse()))
    expect(await deleteDocument('d1', 'tok')).toBeNull()
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(
          {
            data: { document_id: 'd1', status: 'deleting', job_id: 'j3' },
            request_id: 'r',
          },
          202,
        ),
      ),
    )
    const result = await deleteDocument('d1', 'tok')
    expect(result?.status).toBe('deleting')
  })
})
