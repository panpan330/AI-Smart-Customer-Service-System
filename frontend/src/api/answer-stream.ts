import { API_BASE_URL } from './health'
import { ApiError } from './client'
import type { Citation } from '../types'

export interface AnswerQuota {
  limit: number
  used: number
  remaining: number
  reset_at: string
}

export interface AnswerMeta {
  run_id: string
  replayed: boolean
  quota: AnswerQuota | null
}

export interface AnswerDelta {
  content: string
}

export interface AnswerSourceEvent {
  items: Citation[]
}

export interface AnswerIntentEvent {
  intent: string
}

export interface AnswerRouteEvent {
  strategy: string
  knowledge_bases: Array<{ id: string; name: string }>
}

export interface AnswerSuggestionsEvent {
  status: 'ready' | 'skipped'
  items: string[]
}

export interface AnswerUsage {
  tokens: number | null
  quota_remaining: number | null
}

export interface AnswerDone {
  status: 'completed' | 'fallback'
  reason: string
}

export interface AnswerErrorEvent {
  request_id: string
  run_id: string
  phase: string
  partial_answer_saved: boolean
  error: { code: string; message: string; retryable: boolean }
}

export interface AnswerEvent {
  event: string
  id: string
  data: Record<string, unknown>
}

interface ErrorEnvelope {
  error?: { code: string; message: string; retryable: boolean }
}

/**
 * POST the question and consume the SSE stream incrementally.
 *
 * The parser is frame-safe: UTF-8 may split anywhere, one network chunk may
 * carry multiple frames or a frame may span chunks; CRLF/LF, comment pings,
 * trailing fragments and unknown events are all handled. Each complete frame
 * is delivered via `onEvent` in order.
 */
export async function streamAnswer(
  sessionId: string,
  question: string,
  token: string | null,
  signal: AbortSignal,
  onEvent: (event: AnswerEvent) => void,
): Promise<void> {
  const res = await fetch(`${API_BASE_URL}/api/v1/sessions/${sessionId}/answers/stream`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${token ?? ''}`,
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
      'Idempotency-Key': crypto.randomUUID(),
      'X-Request-ID': crypto.randomUUID(),
    },
    body: JSON.stringify({ question }),
    signal,
  })
  if (!res.ok || !res.body) {
    let envelope: ErrorEnvelope | undefined
    try {
      envelope = (await res.json()) as ErrorEnvelope
    } catch {
      envelope = undefined
    }
    const err = envelope?.error
    throw new ApiError(
      res.status,
      err?.code ?? 'HTTP_ERROR',
      err?.message ?? `回答请求失败（HTTP ${res.status}）`,
      err?.retryable ?? false,
    )
  }
  await consumeSse(res.body, signal, onEvent)
}

export async function consumeSse(
  body: ReadableStream<Uint8Array>,
  signal: AbortSignal,
  onEvent: (event: AnswerEvent) => void,
): Promise<void> {
  const reader = body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let eventName = ''
  let eventId = ''
  const dataLines: string[] = []

  function flushFrame(): void {
    if (!eventName || dataLines.length === 0) {
      // 注释 ping（无 event 名）或空帧：忽略，不占事件序号
      eventName = ''
      eventId = ''
      dataLines.length = 0
      return
    }
    try {
      const data = JSON.parse(dataLines.join('\n')) as Record<string, unknown>
      onEvent({ event: eventName, id: eventId, data })
    } catch {
      // 数据解析失败：丢弃该帧，不中断流
    }
    eventName = ''
    eventId = ''
    dataLines.length = 0
  }

  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) {
        break
      }
      buffer += decoder.decode(value, { stream: true })
      for (;;) {
        const newline = buffer.indexOf('\n')
        if (newline < 0) {
          break
        }
        const line = buffer.slice(0, newline).replace(/\r$/, '')
        buffer = buffer.slice(newline + 1)
        if (line === '') {
          flushFrame()
          continue
        }
        if (line.startsWith(':')) {
          continue // 注释 ping
        }
        const colon = line.indexOf(':')
        const field = colon < 0 ? line : line.slice(0, colon)
        const value = colon < 0 ? '' : line.slice(colon + 1).replace(/^ /, '')
        if (field === 'event') {
          eventName = value
        } else if (field === 'id') {
          eventId = value
        } else if (field === 'data') {
          dataLines.push(value)
        }
      }
    }
    // 尾部残片（无换行的最后一行）
    if (buffer.trim()) {
      const line = buffer.replace(/\r$/, '')
      if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).replace(/^ /, ''))
      }
    }
    flushFrame()
  } finally {
    reader.releaseLock()
  }
}
