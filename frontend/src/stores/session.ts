import { ref } from 'vue'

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

let messagesAbort: AbortController | null = null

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
    messagesAbort?.abort()
    messagesAbort = null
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
    loadSessions,
    createSession,
    openSession,
    loadMoreMessages,
    saveFeedback,
    removeFeedback,
    clear,
  }
}
