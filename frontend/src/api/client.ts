import { API_BASE_URL } from './health'
import type {
  DeleteDocumentResponse,
  DocumentDetail,
  DocumentListEnvelope,
  Feedback,
  FeedbackPayload,
  KnowledgeBase,
  KnowledgeBaseListEnvelope,
  KnowledgeBasePayload,
  MessagePage,
  RetryDocumentResponse,
  SessionDetail,
  SessionListEnvelope,
  UploadResponse,
} from '../types'

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public retryable: boolean,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

interface ApiRequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  token?: string | null
  signal?: AbortSignal
}

interface EnvelopeLike<T> {
  data?: T
  error?: { code: string; message: string; retryable: boolean }
}

/**
 * Typed REST client. `returnEnvelope` keeps the whole envelope (pagination
 * list responses carry `meta` beside `data`); otherwise unwraps `data`.
 */
export async function apiRequest<T>(
  path: string,
  options: ApiRequestOptions = {},
  returnEnvelope = false,
): Promise<T> {
  const headers: Record<string, string> = {
    'X-Request-ID': crypto.randomUUID(),
  }
  const isFormData = options.body instanceof FormData
  if (!isFormData) {
    headers['Content-Type'] = 'application/json'
  }
  if (options.token) {
    headers.Authorization = `Bearer ${options.token}`
  }
  const res = await fetch(`${API_BASE_URL}${path}`, {
    method: options.method ?? 'GET',
    headers,
    body:
      options.body !== undefined
        ? isFormData
          ? (options.body as FormData)
          : JSON.stringify(options.body)
        : undefined,
    signal: options.signal,
  })
  // 204 无 body（如取消反馈）：直接返回
  if (res.ok && res.status === 204) {
    return undefined as T
  }
  let envelope: EnvelopeLike<T> | undefined
  try {
    envelope = (await res.json()) as EnvelopeLike<T>
  } catch {
    envelope = undefined
  }
  if (!res.ok) {
    const err = envelope?.error
    throw new ApiError(
      res.status,
      err?.code ?? 'HTTP_ERROR',
      err?.message ?? `请求失败（HTTP ${res.status}）`,
      err?.retryable ?? false,
    )
  }
  if (!envelope || envelope.data === undefined) {
    throw new ApiError(res.status, 'INVALID_RESPONSE', '响应格式错误', false)
  }
  return returnEnvelope ? (envelope as T) : envelope.data
}

// ---- v0.3 conversation API ----

export interface ListSessionsParams {
  page?: number
  page_size?: number
  status?: string
}

export async function listSessions(
  params: ListSessionsParams,
  token: string | null,
  signal?: AbortSignal,
): Promise<SessionListEnvelope> {
  const query = new URLSearchParams()
  if (params.page !== undefined) query.set('page', String(params.page))
  if (params.page_size !== undefined) query.set('page_size', String(params.page_size))
  if (params.status !== undefined) query.set('status', params.status)
  const qs = query.toString()
  return apiRequest<SessionListEnvelope>(
    `/api/v1/sessions${qs ? `?${qs}` : ''}`,
    { token, signal },
    true,
  )
}

export async function createSession(
  payload: { title?: string | null },
  token: string | null,
): Promise<SessionDetail> {
  return apiRequest<SessionDetail>('/api/v1/sessions', {
    method: 'POST',
    body: payload,
    token,
  })
}

export async function getSession(
  sessionId: string,
  token: string | null,
  signal?: AbortSignal,
): Promise<SessionDetail> {
  return apiRequest<SessionDetail>(`/api/v1/sessions/${sessionId}`, {
    token,
    signal,
  })
}

export async function getMessages(
  sessionId: string,
  params: { after_sequence_no?: number; limit?: number },
  token: string | null,
  signal?: AbortSignal,
): Promise<MessagePage> {
  const query = new URLSearchParams()
  if (params.after_sequence_no !== undefined) {
    query.set('after_sequence_no', String(params.after_sequence_no))
  }
  if (params.limit !== undefined) query.set('limit', String(params.limit))
  const qs = query.toString()
  return apiRequest<MessagePage>(
    `/api/v1/sessions/${sessionId}/messages${qs ? `?${qs}` : ''}`,
    { token, signal },
  )
}

export async function putFeedback(
  messageId: string,
  payload: FeedbackPayload,
  token: string | null,
): Promise<Feedback> {
  return apiRequest<Feedback>(`/api/v1/messages/${messageId}/feedback`, {
    method: 'PUT',
    body: payload,
    token,
  })
}

export async function deleteFeedback(
  messageId: string,
  token: string | null,
): Promise<void> {
  return apiRequest<void>(`/api/v1/messages/${messageId}/feedback`, {
    method: 'DELETE',
    token,
  })
}

// ---- v0.4 admin / knowledge base API ----

export async function listKnowledgeBases(
  params: { page?: number; page_size?: number; status?: string },
  token: string | null,
  signal?: AbortSignal,
): Promise<KnowledgeBaseListEnvelope> {
  const query = new URLSearchParams()
  if (params.page !== undefined) query.set('page', String(params.page))
  if (params.page_size !== undefined) query.set('page_size', String(params.page_size))
  if (params.status !== undefined) query.set('status', params.status)
  const qs = query.toString()
  return apiRequest<KnowledgeBaseListEnvelope>(
    `/api/v1/knowledge-bases${qs ? `?${qs}` : ''}`,
    { token, signal },
    true,
  )
}

export async function createKnowledgeBase(
  payload: { name: string; description: string; routing_keywords?: string[] },
  token: string | null,
  signal?: AbortSignal,
): Promise<KnowledgeBase> {
  return apiRequest<KnowledgeBase>('/api/v1/knowledge-bases', {
    method: 'POST',
    body: payload,
    token,
    signal,
  })
}

export async function getKnowledgeBase(
  knowledgeBaseId: string,
  token: string | null,
  signal?: AbortSignal,
): Promise<KnowledgeBase> {
  return apiRequest<KnowledgeBase>(`/api/v1/knowledge-bases/${knowledgeBaseId}`, {
    token,
    signal,
  })
}

export async function updateKnowledgeBase(
  knowledgeBaseId: string,
  payload: KnowledgeBasePayload,
  token: string | null,
  signal?: AbortSignal,
): Promise<KnowledgeBase> {
  return apiRequest<KnowledgeBase>(`/api/v1/knowledge-bases/${knowledgeBaseId}`, {
    method: 'PATCH',
    body: payload,
    token,
    signal,
  })
}

export async function listDocuments(
  knowledgeBaseId: string,
  params: { page?: number; page_size?: number; status?: string },
  token: string | null,
  signal?: AbortSignal,
): Promise<DocumentListEnvelope> {
  const query = new URLSearchParams()
  if (params.page !== undefined) query.set('page', String(params.page))
  if (params.page_size !== undefined) query.set('page_size', String(params.page_size))
  if (params.status !== undefined) query.set('status', params.status)
  const qs = query.toString()
  return apiRequest<DocumentListEnvelope>(
    `/api/v1/knowledge-bases/${knowledgeBaseId}/documents${qs ? `?${qs}` : ''}`,
    { token, signal },
    true,
  )
}

export async function uploadDocument(
  knowledgeBaseId: string,
  file: File,
  token: string | null,
  signal?: AbortSignal,
): Promise<UploadResponse> {
  const form = new FormData()
  form.append('file', file)
  return apiRequest<UploadResponse>(
    `/api/v1/knowledge-bases/${knowledgeBaseId}/documents`,
    { method: 'POST', body: form, token, signal },
  )
}

export async function getDocument(
  documentId: string,
  token: string | null,
  signal?: AbortSignal,
): Promise<DocumentDetail> {
  return apiRequest<DocumentDetail>(`/api/v1/documents/${documentId}`, {
    token,
    signal,
  })
}

export async function retryDocument(
  documentId: string,
  token: string | null,
  signal?: AbortSignal,
): Promise<RetryDocumentResponse> {
  return apiRequest<RetryDocumentResponse>(`/api/v1/documents/${documentId}/retry`, {
    method: 'POST',
    token,
    signal,
  })
}

export async function deleteDocument(
  documentId: string,
  token: string | null,
  signal?: AbortSignal,
): Promise<DeleteDocumentResponse | null> {
  const result = await apiRequest<DeleteDocumentResponse | null>(
    `/api/v1/documents/${documentId}`,
    { method: 'DELETE', token, signal },
  )
  return result ?? null
}
