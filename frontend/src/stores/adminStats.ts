import { ref } from 'vue'

import {
  ApiError,
  getAdminMetricsDaily,
  getAdminMetricsOverview,
  getAdminSessionDetail,
  getAdminSessionMessages,
  listAdminFeedback,
  listAdminSessions,
} from '../api/client'
import type {
  AdminDailyItem,
  AdminFeedbackItem,
  AdminMetricsOverview,
  AdminSessionDetail,
  AdminSessionItem,
  PaginationMeta,
} from '../types'
import { useAuth } from './auth'

// ---- sessions list ----

const sessions = ref<AdminSessionItem[]>([])
const sessionsMeta = ref<PaginationMeta | null>(null)
const sessionsLoading = ref(false)
const sessionsError = ref<string | null>(null)
const sessionsPage = ref(1)
const sessionsIntent = ref<string | undefined>(undefined)
const sessionsHasDislike = ref<boolean | undefined>(undefined)

// ---- feedback list ----

const feedbacks = ref<AdminFeedbackItem[]>([])
const feedbackMeta = ref<PaginationMeta | null>(null)
const feedbackLoading = ref(false)
const feedbackError = ref<string | null>(null)
const feedbackPage = ref(1)
const feedbackRating = ref<string | undefined>(undefined)

// ---- metrics ----

const overview = ref<AdminMetricsOverview | null>(null)
const overviewLoading = ref(false)
const overviewError = ref<string | null>(null)
const dailyItems = ref<AdminDailyItem[]>([])
const dailyLoading = ref(false)
const dailyError = ref<string | null>(null)
const dailyTimezone = ref<string>('Asia/Shanghai')

// ---- session detail ----

const activeSession = ref<AdminSessionDetail | null>(null)

// ---- 陈旧响应防护（同 admin.ts 模式）----

let sessionsCtrl: AbortController | null = null
let feedbackCtrl: AbortController | null = null
let overviewCtrl: AbortController | null = null
let dailyCtrl: AbortController | null = null
let detailCtrl: AbortController | null = null
let sessionsGen = 0
let feedbackGen = 0
let overviewGen = 0
let dailyGen = 0
let detailGen = 0

function isAbortError(err: unknown): boolean {
  return err instanceof DOMException && err.name === 'AbortError'
}

function cancelRequests(): void {
  sessionsCtrl?.abort()
  sessionsCtrl = null
  feedbackCtrl?.abort()
  feedbackCtrl = null
  overviewCtrl?.abort()
  overviewCtrl = null
  dailyCtrl?.abort()
  dailyCtrl = null
  detailCtrl?.abort()
  detailCtrl = null
  sessionsGen += 1
  feedbackGen += 1
  overviewGen += 1
  dailyGen += 1
  detailGen += 1
}

export function useAdminStatsStore() {
  const auth = useAuth()

  async function loadSessions(page = 1): Promise<void> {
    sessionsCtrl?.abort()
    const ctrl = new AbortController()
    sessionsCtrl = ctrl
    const gen = ++sessionsGen
    sessionsLoading.value = true
    sessionsError.value = null
    try {
      const envelope = await listAdminSessions(
        {
          page,
          page_size: 20,
          intent: sessionsIntent.value,
          has_dislike: sessionsHasDislike.value,
        },
        auth.token.value,
        ctrl.signal,
      )
      if (gen !== sessionsGen) return
      sessions.value = envelope.data.items
      sessionsMeta.value = envelope.meta
      sessionsPage.value = page
    } catch (err) {
      if (isAbortError(err)) return
      if (gen !== sessionsGen) return
      sessionsError.value = err instanceof ApiError ? err.message : '加载会话列表失败'
    } finally {
      if (gen === sessionsGen) sessionsLoading.value = false
    }
  }

  async function loadFeedback(page = 1): Promise<void> {
    feedbackCtrl?.abort()
    const ctrl = new AbortController()
    feedbackCtrl = ctrl
    const gen = ++feedbackGen
    feedbackLoading.value = true
    feedbackError.value = null
    try {
      const envelope = await listAdminFeedback(
        { page, page_size: 20, rating: feedbackRating.value },
        auth.token.value,
        ctrl.signal,
      )
      if (gen !== feedbackGen) return
      feedbacks.value = envelope.data.items
      feedbackMeta.value = envelope.meta
      feedbackPage.value = page
    } catch (err) {
      if (isAbortError(err)) return
      if (gen !== feedbackGen) return
      feedbackError.value = err instanceof ApiError ? err.message : '加载反馈列表失败'
    } finally {
      if (gen === feedbackGen) feedbackLoading.value = false
    }
  }

  async function loadOverview(): Promise<void> {
    overviewCtrl?.abort()
    const ctrl = new AbortController()
    overviewCtrl = ctrl
    const gen = ++overviewGen
    overviewLoading.value = true
    overviewError.value = null
    try {
      const envelope = await getAdminMetricsOverview({}, auth.token.value, ctrl.signal)
      if (gen !== overviewGen) return
      overview.value = envelope.data
    } catch (err) {
      if (isAbortError(err)) return
      if (gen !== overviewGen) return
      overviewError.value = err instanceof ApiError ? err.message : '加载指标概览失败'
    } finally {
      if (gen === overviewGen) overviewLoading.value = false
    }
  }

  async function loadDaily(): Promise<void> {
    dailyCtrl?.abort()
    const ctrl = new AbortController()
    dailyCtrl = ctrl
    const gen = ++dailyGen
    dailyLoading.value = true
    dailyError.value = null
    try {
      const envelope = await getAdminMetricsDaily({}, auth.token.value, ctrl.signal)
      if (gen !== dailyGen) return
      dailyItems.value = envelope.data.items
      dailyTimezone.value = envelope.data.timezone
    } catch (err) {
      if (isAbortError(err)) return
      if (gen !== dailyGen) return
      dailyError.value = err instanceof ApiError ? err.message : '加载每日问答折线数据失败'
    } finally {
      if (gen === dailyGen) dailyLoading.value = false
    }
  }

  async function loadSessionDetail(sessionId: string): Promise<AdminSessionDetail | null> {
    detailCtrl?.abort()
    const ctrl = new AbortController()
    detailCtrl = ctrl
    const gen = ++detailGen
    try {
      const detail = await getAdminSessionDetail(sessionId, auth.token.value, ctrl.signal)
      if (gen !== detailGen) return null
      activeSession.value = detail
      return detail
    } catch (err) {
      if (isAbortError(err)) return null
      if (gen !== detailGen) return null
      throw err
    }
  }

  async function loadSessionMessages(
    sessionId: string,
  ): Promise<import('../types').MessagePage | null> {
    try {
      return await getAdminSessionMessages(
        sessionId,
        { after_sequence_no: 0, limit: 100 },
        auth.token.value,
      )
    } catch {
      return null
    }
  }

  function clear(): void {
    cancelRequests()
    sessions.value = []
    sessionsMeta.value = null
    sessionsError.value = null
    feedbacks.value = []
    feedbackMeta.value = null
    feedbackError.value = null
    overview.value = null
    overviewError.value = null
    dailyItems.value = []
    dailyError.value = null
    activeSession.value = null
  }

  return {
    // sessions
    sessions,
    sessionsMeta,
    sessionsLoading,
    sessionsError,
    sessionsPage,
    sessionsIntent,
    sessionsHasDislike,
    loadSessions,
    // feedback
    feedbacks,
    feedbackMeta,
    feedbackLoading,
    feedbackError,
    feedbackPage,
    feedbackRating,
    loadFeedback,
    // metrics
    overview,
    overviewLoading,
    overviewError,
    dailyItems,
    dailyLoading,
    dailyError,
    dailyTimezone,
    loadOverview,
    loadDaily,
    // session detail
    activeSession,
    loadSessionDetail,
    loadSessionMessages,
    clear,
  }
}
