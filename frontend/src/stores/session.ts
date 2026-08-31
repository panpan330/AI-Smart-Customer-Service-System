import { ref } from 'vue'

import { streamAnswer, type AnswerEvent } from '../api/answer-stream'
import {
  ApiError,
  createSession as apiCreateSession,
  deleteFeedback,
  getMessages,
  getSession,
  listSessions,
  putFeedback,
} from '../api/client'
import type {
  ChatMessage,
  Citation,
  FeedbackPayload,
  PaginationMeta,
  SessionDetail,
  SessionSummary,
} from '../types'
import { useAuth } from './auth'

const sessions = ref<SessionSummary[]>([])
const sessionsMeta = ref<PaginationMeta | null>(null)
const sessionsLoading = ref(false)
const sessionsError = ref<string | null>(null)
const sessionsPage = ref(1)
const creatingSession = ref(false)
const createError = ref<string | null>(null)

const activeSessionId = ref<string | null>(null)
const activeSession = ref<SessionDetail | null>(null)
const messages = ref<ChatMessage[]>([])
const hasMore = ref(false)
const nextAfterSequenceNo = ref(0)
const messagesLoading = ref(false)
const messagesError = ref<string | null>(null)
const loadingMore = ref(false)
const savingFeedbackIds = ref<Set<string>>(new Set())

// v0.7 answer streaming state
const questionDraft = ref('')
const sendingQuestion = ref(false)
const answerError = ref<string | null>(null)
const streamedContent = ref('')
const streamSources = ref<Citation[]>([])
const streamIntent = ref<string | null>(null)
const streamSuggestions = ref<string[]>([])
const streamRoute = ref<Array<{ id: string; name: string }>>([])
const streamPhase = ref<'idle' | 'streaming' | 'done' | 'error'>('idle')
const remainingQuota = ref<number | null>(null)
const quotaLimit = ref<number | null>(null)

let messagesAbort: AbortController | null = null
let answerAbort: AbortController | null = null

export function useSessionStore() {
  const auth = useAuth()

  async function loadSessions(page = 1): Promise<void> {
    sessionsLoading.value = true
    sessionsError.value = null
    try {
      const envelope = await listSessions(
        { page, page_size: 20 },
        auth.token.value,
      )
      sessions.value = envelope.data.items
      sessionsMeta.value = envelope.meta
      sessionsPage.value = page
    } catch (err) {
      sessionsError.value =
        err instanceof ApiError ? err.message : '加载会话列表失败'
    } finally {
      sessionsLoading.value = false
    }
  }

  async function createSession(title?: string | null): Promise<SessionDetail> {
    creatingSession.value = true
    createError.value = null
    try {
      const detail = await apiCreateSession(
        { title: title ?? null },
        auth.token.value,
      )
      await loadSessions(1)
      return detail
    } catch (err) {
      createError.value =
        err instanceof ApiError ? err.message : '创建会话失败'
      throw err
    } finally {
      creatingSession.value = false
    }
  }

  async function openSession(id: string): Promise<void> {
    abortAnswer()
    // 打开/切换会话时清空上一个会话的流式回答状态，避免：
    // 1) 回答完成后 streamPhase 停在 'done'（≠'idle'）导致最新回答在历史下方重复显示；
    // 2) 切换会话后残留上次回答（流式面板/引用在其它会话中仍可见）。
    streamedContent.value = ''
    streamSources.value = []
    streamIntent.value = null
    streamSuggestions.value = []
    streamRoute.value = []
    streamPhase.value = 'idle'
    answerError.value = null
    messagesAbort?.abort()
    messagesAbort = new AbortController()
    activeSessionId.value = id
    messagesLoading.value = true
    messagesError.value = null
    try {
      const [detail, page] = await Promise.all([
        getSession(id, auth.token.value, messagesAbort.signal),
        getMessages(
          id,
          { after_sequence_no: 0, limit: 50 },
          auth.token.value,
          messagesAbort.signal,
        ),
      ])
      activeSession.value = detail
      messages.value = page.items
      hasMore.value = page.has_more
      nextAfterSequenceNo.value = page.next_after_sequence_no
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        return
      }
      messagesError.value =
        err instanceof ApiError ? err.message : '加载会话失败'
      if (err instanceof ApiError && err.status === 404) {
        activeSession.value = null
        messages.value = []
        hasMore.value = false
        nextAfterSequenceNo.value = 0
      }
    } finally {
      messagesLoading.value = false
    }
  }

  async function loadMoreMessages(): Promise<void> {
    if (
      !activeSessionId.value ||
      loadingMore.value ||
      !hasMore.value
    ) {
      return
    }
    loadingMore.value = true
    try {
      const page = await getMessages(
        activeSessionId.value,
        { after_sequence_no: nextAfterSequenceNo.value, limit: 50 },
        auth.token.value,
      )
      const seen = new Set(messages.value.map((m) => m.sequence_no))
      const merged = [
        ...messages.value,
        ...page.items.filter((m) => !seen.has(m.sequence_no)),
      ]
      merged.sort((a, b) => a.sequence_no - b.sequence_no)
      messages.value = merged
      hasMore.value = page.has_more
      nextAfterSequenceNo.value = page.next_after_sequence_no
    } finally {
      loadingMore.value = false
    }
  }

  async function saveFeedback(
    messageId: string,
    payload: FeedbackPayload,
  ): Promise<void> {
    if (savingFeedbackIds.value.has(messageId)) {
      return
    }
    savingFeedbackIds.value.add(messageId)
    try {
      const feedback = await putFeedback(
        messageId,
        payload,
        auth.token.value,
      )
      const msg = messages.value.find((m) => m.id === messageId)
      if (msg) {
        msg.feedback = feedback
      }
    } finally {
      savingFeedbackIds.value.delete(messageId)
    }
  }

  async function removeFeedback(messageId: string): Promise<void> {
    if (savingFeedbackIds.value.has(messageId)) {
      return
    }
    savingFeedbackIds.value.add(messageId)
    try {
      await deleteFeedback(messageId, auth.token.value)
      const msg = messages.value.find((m) => m.id === messageId)
      if (msg) {
        msg.feedback = null
      }
    } finally {
      savingFeedbackIds.value.delete(messageId)
    }
  }

  // ---- v0.7 answer streaming ----

  function onAnswerEvent(event: AnswerEvent): void {
    if (event.event === 'meta') {
      const data = event.data as { quota?: { remaining: number; limit: number } | null }
      const quota = data.quota
      if (quota) {
        remainingQuota.value = quota.remaining
        quotaLimit.value = quota.limit
      }
    } else if (event.event === 'delta') {
      const data = event.data as { content?: string }
      if (typeof data.content === 'string') {
        streamedContent.value += data.content
      }
    } else if (event.event === 'sources') {
      const data = event.data as { items?: Citation[] }
      if (Array.isArray(data.items)) {
        streamSources.value = data.items
      }
    } else if (event.event === 'intent') {
      const data = event.data as { intent?: string }
      if (typeof data.intent === 'string') {
        streamIntent.value = data.intent
      }
    } else if (event.event === 'route') {
      const data = event.data as { knowledge_bases?: Array<{ id: string; name: string }> }
      if (Array.isArray(data.knowledge_bases)) {
        streamRoute.value = data.knowledge_bases
      }
    } else if (event.event === 'suggestions') {
      const data = event.data as { items?: string[] }
      if (Array.isArray(data.items)) {
        streamSuggestions.value = data.items
      }
    } else if (event.event === 'usage') {
      const data = event.data as { quota_remaining?: number | null }
      if (typeof data.quota_remaining === 'number') {
        remainingQuota.value = data.quota_remaining
      }
    } else if (event.event === 'error') {
      const data = event.data as {
        error?: { message?: string }
      }
      answerError.value = data.error?.message ?? '回答未完成'
      streamPhase.value = 'error'
    } else if (event.event === 'done') {
      streamPhase.value = 'done'
    }
  }

  async function sendQuestion(): Promise<void> {
    const question = questionDraft.value.trim()
    if (
      !question ||
      !activeSessionId.value ||
      sendingQuestion.value ||
      !auth.token.value
    ) {
      return
    }
    sendingQuestion.value = true
    answerError.value = null
    streamedContent.value = ''
    streamSources.value = []
    streamIntent.value = null
    streamSuggestions.value = []
    streamRoute.value = []
    streamPhase.value = 'streaming'
    answerAbort = new AbortController()
    const sessionId = activeSessionId.value
    try {
      await streamAnswer(
        sessionId,
        question,
        auth.token.value,
        answerAbort.signal,
        onAnswerEvent,
      )
      questionDraft.value = ''
      if ((streamPhase.value as unknown as string) !== 'error') {
        // 正常/兜底终止：先本地修正侧栏摘要，再刷新历史，引用与终态文本可见
        updateSessionSummaryOnAnswer(sessionId, streamedContent.value)
        await openSession(sessionId)
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        streamPhase.value = 'idle'
        return
      }
      if (
        err instanceof ApiError &&
        err.status === 429 &&
        err.code === 'DAILY_QUOTA_EXCEEDED'
      ) {
        remainingQuota.value = 0
        answerError.value = '今日提问次数已用完，请明天再试。'
      } else {
        answerError.value =
          err instanceof Error && err.message ? err.message : '回答未完成'
      }
      streamPhase.value = 'error'
    } finally {
      sendingQuestion.value = false
      answerAbort = null
    }
  }

  function abortAnswer(): void {
    answerAbort?.abort()
    answerAbort = null
  }

  // 回答进入正常/兜底终态后，本地精确修正侧栏会话摘要（本轮用户问题 + 助手回答两条），
  // 避免侧栏停留在过期的“0 条 · 暂无消息”。不发额外请求，不引入分页/取消竞态；
  // 预览取流式草稿的单行压缩，真实历史以打开会话后的消息列表为准。
  function updateSessionSummaryOnAnswer(sessionId: string, answerContent: string): void {
    const summary = sessions.value.find((item) => item.id === sessionId)
    if (!summary) return
    summary.message_count += 2
    summary.last_message_at = new Date().toISOString()
    const preview = answerContent.replace(/\s+/g, ' ').trim()
    if (preview) {
      summary.last_message_preview = preview
    }
  }

  function clear(): void {
    sessions.value = []
    sessionsMeta.value = null
    sessionsLoading.value = false
    sessionsError.value = null
    sessionsPage.value = 1
    creatingSession.value = false
    createError.value = null
    activeSessionId.value = null
    activeSession.value = null
    messages.value = []
    hasMore.value = false
    nextAfterSequenceNo.value = 0
    messagesLoading.value = false
    messagesError.value = null
    loadingMore.value = false
    savingFeedbackIds.value = new Set()
    questionDraft.value = ''
    sendingQuestion.value = false
    answerError.value = null
    streamedContent.value = ''
    streamSources.value = []
    streamIntent.value = null
    streamSuggestions.value = []
    streamRoute.value = []
    streamPhase.value = 'idle'
    remainingQuota.value = null
    quotaLimit.value = null
    messagesAbort?.abort()
    messagesAbort = null
    answerAbort?.abort()
    answerAbort = null
  }

  return {
    sessions,
    sessionsMeta,
    sessionsLoading,
    sessionsError,
    sessionsPage,
    creatingSession,
    createError,
    activeSessionId,
    activeSession,
    messages,
    hasMore,
    nextAfterSequenceNo,
    messagesLoading,
    messagesError,
    loadingMore,
    savingFeedbackIds,
    questionDraft,
    sendingQuestion,
    answerError,
    streamedContent,
    streamSources,
    streamIntent,
    streamSuggestions,
    streamRoute,
    streamPhase,
    remainingQuota,
    quotaLimit,
    loadSessions,
    createSession,
    openSession,
    loadMoreMessages,
    saveFeedback,
    removeFeedback,
    sendQuestion,
    abortAnswer,
    clear,
  }
}
