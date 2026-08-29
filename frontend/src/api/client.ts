import { API_BASE_URL } from './health'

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
  method?: 'GET' | 'POST'
  body?: unknown
  token?: string | null
  signal?: AbortSignal
}

interface EnvelopeLike<T> {
  data?: T
  error?: { code: string; message: string; retryable: boolean }
}

export async function apiRequest<T>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<T> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    'X-Request-ID': crypto.randomUUID(),
  }
  if (options.token) {
    headers.Authorization = `Bearer ${options.token}`
  }
  const res = await fetch(`${API_BASE_URL}${path}`, {
    method: options.method ?? 'GET',
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    signal: options.signal,
  })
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
  return envelope.data
}
