<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useAuth } from '../stores/auth'
import { useAdminStore } from '../stores/admin'
import { useSessionStore } from '../stores/session'
import type { ChatMessage, FeedbackRating } from '../types'

const route = useRoute()
const router = useRouter()
const auth = useAuth()
const adminStore = useAdminStore()
const store = useSessionStore()

const showCreateForm = ref(false)
const newTitle = ref('')
const feedbackError = ref<string | null>(null)
const editingFeedback = ref<string | null>(null)
const draftComments = ref<Record<string, string>>({})
const draftRatings = ref<Record<string, FeedbackRating>>({})

const STATUS_LABELS: Record<string, string> = {
  completed: '已完成',
  pending: '等待中',
  streaming: '生成中',
  failed: '生成失败',
  cancelled: '已取消',
}

const INTENT_LABELS: Record<string, string> = {
  product_consultation: '产品咨询',
  after_sales: '售后问题',
  chitchat: '闲聊',
  complaint: '投诉',
  unknown: '未识别',
}

function intentLabel(intent: string | null | undefined): string | null {
  if (!intent) return null
  return INTENT_LABELS[intent] ?? INTENT_LABELS.unknown
}

const questionInput = ref<HTMLTextAreaElement | null>(null)

function onSuggestionClick(text: string): void {
  if (!text) return
  // 只填入输入框并聚焦，不自动发送（避免误扣配额/额外模型调用）
  store.questionDraft.value = text
  const input = questionInput.value
  if (input) {
    input.focus()
  }
}

// API（build_message_out）统一返回小写 status；兼容历史大写输入
function statusLabel(status: string): string {
  const key = STATUS_LABELS[status] ? status : status.toLowerCase()
  return STATUS_LABELS[key] ?? status
}

function formatTime(iso: string | null): string {
  if (!iso) return '暂无消息'
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(iso))
}

function isSaving(messageId: string): boolean {
  return store.savingFeedbackIds.value.has(messageId)
}

async function onCreate(): Promise<void> {
  try {
    const detail = await store.createSession(
      newTitle.value.trim() ? newTitle.value : null,
    )
    newTitle.value = ''
    showCreateForm.value = false
    await router.push(`/sessions/${detail.id}`)
  } catch {
    // 错误已写入 store.createError 由模板展示
  }
}

function pickRating(messageId: string, rating: FeedbackRating): void {
  draftRatings.value[messageId] = rating
}

async function onSaveFeedback(message: ChatMessage): Promise<void> {
  feedbackError.value = null
  const rating =
    draftRatings.value[message.id] ?? message.feedback?.rating ?? 'like'
  const raw = draftComments.value[message.id] ?? ''
  // 前端输入框为空时发送 null（服务端原样保存字符串，不自动 trim）
  const comment = raw.trim() ? raw : null
  try {
    await store.saveFeedback(message.id, { rating, comment })
    delete draftComments.value[message.id]
    delete draftRatings.value[message.id]
    editingFeedback.value = null
  } catch (err) {
    feedbackError.value =
      err instanceof Error ? err.message : '保存反馈失败'
  }
}

function startEdit(messageId: string): void {
  const msg = store.messages.value.find((m) => m.id === messageId)
  draftComments.value[messageId] = msg?.feedback?.comment ?? ''
  editingFeedback.value = messageId
}

async function onRemoveFeedback(messageId: string): Promise<void> {
  feedbackError.value = null
  try {
    await store.removeFeedback(messageId)
    delete draftComments.value[messageId]
    delete draftRatings.value[messageId]
    editingFeedback.value = null
  } catch (err) {
    feedbackError.value =
      err instanceof Error ? err.message : '取消反馈失败'
  }
}

async function onLoadMore(): Promise<void> {
  try {
    await store.loadMoreMessages()
  } catch (err) {
    feedbackError.value =
      err instanceof Error ? err.message : '加载更多消息失败'
  }
}

function onLogout(): void {
  store.clear()
  adminStore.clear() // 退出登录：取消进行中的管理员请求并清空数据，防止串账号
  auth.logout()
}

function onSendQuestion(): void {
  void store.sendQuestion()
}

function onKeydownEnter(event: KeyboardEvent): void {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    onSendQuestion()
  }
}

// 路由深链：/sessions/:session_id 加载指定会话；/ 为无选中会话状态
watch(
  () => route.params.session_id,
  (id) => {
    if (typeof id === 'string') {
      void store.openSession(id)
    } else {
      store.activeSessionId.value = null
      store.activeSession.value = null
      store.messages.value = []
      store.hasMore.value = false
    }
  },
  { immediate: true },
)

// 用户切换/退出后清空会话数据，避免展示前一用户缓存
watch(
  () => auth.user.value,
  (user) => {
    if (user === null) {
      store.clear()
    }
  },
)

onMounted(() => {
  void store.loadSessions(1)
})
</script>

<template>
  <div class="workspace">
    <aside class="sidebar">
      <header class="sidebar-header">
        <button
          class="btn primary"
          data-test="new-session"
          @click="showCreateForm = !showCreateForm"
        >
          新建会话
        </button>
        <form
          v-if="showCreateForm"
          class="create-form"
          @submit.prevent="onCreate"
        >
          <label for="session-title">会话标题（可选）</label>
          <input
            id="session-title"
            v-model="newTitle"
            maxlength="200"
            placeholder="例如：退换货咨询"
            data-test="session-title"
          />
          <button
            type="submit"
            class="btn"
            :disabled="store.creatingSession.value"
            data-test="create-submit"
          >
            {{ store.creatingSession.value ? '创建中…' : '创建' }}
          </button>
          <span
            v-if="store.createError.value"
            class="error"
            data-test="create-error"
            >{{ store.createError.value }}</span
          >
        </form>
      </header>

      <div v-if="store.sessionsLoading.value" class="hint">加载中…</div>
      <div
        v-else-if="store.sessionsError.value"
        class="error"
        data-test="sessions-error"
      >
        {{ store.sessionsError.value }}
      </div>
      <ul
        v-else-if="store.sessions.value.length > 0"
        class="session-list"
      >
        <li
          v-for="s in store.sessions.value"
          :key="s.id"
          :class="{ active: s.id === store.activeSessionId.value }"
        >
          <button
            class="session-item"
            data-test="session-item"
            @click="router.push(`/sessions/${s.id}`)"
          >
            <span class="session-title">{{ s.title }}</span>
            <span class="session-meta"
              >{{ s.message_count }} 条 · {{ formatTime(s.last_message_at)
              }}<template v-if="s.last_message_preview">
                · {{ s.last_message_preview }}</template
              ></span
            >
          </button>
        </li>
      </ul>
      <div
        v-else
        class="hint"
        data-test="sessions-empty"
      >
        还没有会话，点击“新建会话”开始
      </div>

      <div
        v-if="
          store.sessionsMeta.value &&
          store.sessionsMeta.value.total_pages > 1
        "
        class="pager"
        data-test="sessions-pager"
      >
        <button
          :disabled="store.sessionsPage.value <= 1"
          @click="store.loadSessions(store.sessionsPage.value - 1)"
        >
          上一页
        </button>
        <span
          >{{ store.sessionsPage.value }} /
          {{ store.sessionsMeta.value.total_pages }}</span
        >
        <button
          :disabled="
            store.sessionsPage.value >= store.sessionsMeta.value.total_pages
          "
          @click="store.loadSessions(store.sessionsPage.value + 1)"
        >
          下一页
        </button>
      </div>

      <footer class="sidebar-footer">
        <div
          v-if="auth.user.value?.role === 'admin'"
          class="admin-nav"
          data-test="admin-nav"
        >
          <button class="btn" @click="router.push('/admin/metrics')">
            指标概览
          </button>
          <button class="btn" @click="router.push('/admin/sessions')">
            会话列表
          </button>
          <button class="btn" @click="router.push('/admin/feedback')">
            反馈列表
          </button>
          <button class="btn" @click="router.push('/admin/knowledge-bases')">
            知识库管理
          </button>
        </div>
        <button class="btn" data-test="status-link" @click="router.push('/status')">
          系统状态
        </button>
        <button class="btn" data-test="logout" @click="onLogout">
          退出登录
        </button>
      </footer>
    </aside>

    <main class="history">
      <template v-if="!store.activeSessionId.value">
        <div class="empty" data-test="workspace-empty">
          选择或创建一个会话开始
        </div>
      </template>
      <template v-else>
        <header class="history-header">
          <h2 data-test="session-title-display">
            {{ store.activeSession.value?.title }}
          </h2>
          <span v-if="store.activeSession.value" class="history-count"
            >共 {{ store.activeSession.value.message_count }} 条消息</span
          >
        </header>

        <div
          v-if="store.messagesError.value"
          class="error panel"
          data-test="messages-error"
        >
          {{ store.messagesError.value }}
        </div>
        <div v-else-if="store.messagesLoading.value" class="hint">
          加载中…
        </div>
        <div v-else class="message-list">
          <div
            v-for="m in store.messages.value"
            :key="m.id"
            :class="['message', m.role]"
            data-test="message"
          >
            <div class="bubble">
              <template
                v-if="m.role === 'assistant' && m.status !== 'completed'"
              >
                <span class="status-badge" data-test="message-status">{{
                  statusLabel(m.status)
                }}</span>
              </template>
              <template v-else>
                <p class="content">{{ m.content }}</p>
              </template>

              <span
                v-if="m.role === 'user' && intentLabel(m.intent)"
                class="intent-tag"
                data-test="message-intent"
                >{{ intentLabel(m.intent) }}</span
              >

              <div
                v-if="
                  m.role === 'assistant' &&
                  m.status === 'completed' &&
                  m.citations.length > 0
                "
                class="stream-sources"
                data-test="citation-sources"
              >
                <div
                  v-for="c in m.citations"
                  :key="c.source_no"
                  class="source-item"
                  data-test="source-item"
                >
                  <span class="source-key">{{ c.citation_key }}</span>
                  <span class="source-name">{{ c.document_name }}</span>
                  <span v-if="c.heading" class="source-heading">{{
                    c.heading
                  }}</span>
                  <p class="source-snippet">{{ c.snippet }}</p>
                </div>
              </div>

              <div
                v-if="
                  m.role === 'assistant' &&
                  m.status === 'completed' &&
                  m.suggestions.length > 0
                "
                class="suggestions"
                data-test="message-suggestions"
              >
                <span class="suggestions-label">你可以接着问：</span>
                <button
                  v-for="s in m.suggestions"
                  :key="s"
                  class="suggestion-chip"
                  data-test="suggestion-chip"
                  type="button"
                  @click="onSuggestionClick(s)"
                >
                  {{ s }}
                </button>
              </div>

              <div
                v-if="m.role === 'assistant' && m.status === 'completed'"
                class="feedback"
                data-test="feedback"
              >
                <template v-if="m.feedback">
                  <div class="feedback-row">
                    <span
                      :class="['rating-chip', m.feedback.rating]"
                      data-test="feedback-current"
                      >{{
                        m.feedback.rating === 'like' ? '有帮助' : '需改进'
                      }}</span
                    >
                    <button
                      v-if="editingFeedback !== m.id"
                      class="link"
                      :disabled="isSaving(m.id)"
                      data-test="edit-feedback"
                      @click="startEdit(m.id)"
                    >
                      修改
                    </button>
                    <button
                      class="link"
                      :disabled="isSaving(m.id)"
                      data-test="remove-feedback"
                      @click="onRemoveFeedback(m.id)"
                    >
                      取消反馈
                    </button>
                  </div>
                  <textarea
                    v-if="editingFeedback === m.id"
                    v-model="draftComments[m.id]"
                    class="feedback-comment"
                    maxlength="1000"
                    :aria-label="`对消息 ${m.sequence_no} 的反馈说明`"
                    data-test="feedback-comment"
                  ></textarea>
                  <p
                    v-else-if="m.feedback.comment"
                    class="feedback-comment-view"
                    data-test="feedback-comment-display"
                  >
                    {{ m.feedback.comment }}
                  </p>
                  <button
                    v-if="editingFeedback === m.id"
                    class="btn"
                    :disabled="isSaving(m.id)"
                    data-test="save-feedback"
                    @click="onSaveFeedback(m)"
                  >
                    保存
                  </button>
                </template>
                <template v-else>
                  <div class="feedback-row">
                    <button
                      :class="{
                        active: draftRatings[m.id] === 'like',
                      }"
                      :disabled="isSaving(m.id)"
                      data-test="feedback-like"
                      @click="pickRating(m.id, 'like')"
                    >
                      👍 有帮助
                    </button>
                    <button
                      :class="{
                        active: draftRatings[m.id] === 'dislike',
                      }"
                      :disabled="isSaving(m.id)"
                      data-test="feedback-dislike"
                      @click="pickRating(m.id, 'dislike')"
                    >
                      👎 需改进
                    </button>
                  </div>
                  <div v-if="draftRatings[m.id]" class="feedback-edit">
                    <textarea
                      v-model="draftComments[m.id]"
                      class="feedback-comment"
                      maxlength="1000"
                      placeholder="可选反馈说明（最多 1000 字）"
                      :aria-label="`对消息 ${m.sequence_no} 的反馈说明`"
                      data-test="feedback-comment"
                    ></textarea>
                    <button
                      class="btn"
                      :disabled="isSaving(m.id)"
                      data-test="save-feedback"
                      @click="onSaveFeedback(m)"
                    >
                      保存
                    </button>
                  </div>
                </template>
                <span
                  v-if="feedbackError"
                  class="error"
                  data-test="feedback-error"
                  >{{ feedbackError }}</span
                >
              </div>
            </div>
          </div>

          <div v-if="store.hasMore.value" class="load-more">
            <button
              :disabled="store.loadingMore.value"
              data-test="load-more"
              @click="onLoadMore"
            >
              {{ store.loadingMore.value ? '加载中…' : '加载更多' }}
            </button>
          </div>

          <div
            v-if="store.streamPhase.value !== 'idle'"
            class="stream-panel"
            data-test="stream-panel"
          >
            <span
              v-if="intentLabel(store.streamIntent.value)"
              class="intent-tag"
              data-test="stream-intent"
              >{{ intentLabel(store.streamIntent.value) }}</span
            >
            <div
              v-if="store.streamRoute.value.length"
              class="route-note"
              data-test="stream-route"
            >
              知识库：{{ store.streamRoute.value.map((kb) => kb.name).join('、') }}
            </div>
            <div
              v-if="store.streamedContent.value"
              class="stream-draft"
              data-test="stream-draft"
            >
              <p class="content">
                {{ store.streamedContent.value
                }}<span
                  v-if="store.streamPhase.value === 'streaming'"
                  class="stream-caret"
                  data-test="stream-caret"
                  >▌</span
                >
              </p>
            </div>
            <div v-if="store.streamSources.value.length" class="stream-sources" data-test="stream-sources">
              <div
                v-for="c in store.streamSources.value"
                :key="c.source_no"
                class="source-item"
                data-test="source-item"
              >
                <span class="source-key">{{ c.citation_key }}</span>
                <span class="source-name">{{ c.document_name }}</span>
                <span v-if="c.heading" class="source-heading">{{ c.heading }}</span>
                <p class="source-snippet">{{ c.snippet }}</p>
              </div>
            </div>
            <div
              v-if="store.streamSuggestions.value.length"
              class="suggestions"
              data-test="stream-suggestions"
            >
              <span class="suggestions-label">你可以接着问：</span>
              <button
                v-for="s in store.streamSuggestions.value"
                :key="s"
                class="suggestion-chip"
                data-test="suggestion-chip"
                type="button"
                @click="onSuggestionClick(s)"
              >
                {{ s }}
              </button>
            </div>
            <div v-if="store.answerError.value" class="error" data-test="answer-error">
              {{ store.answerError.value }}
            </div>
          </div>

          <div
            v-if="store.remainingQuota.value !== null"
            class="quota-hint"
            data-test="quota-hint"
          >
            今日剩余
            <span v-if="store.remainingQuota.value > 0" class="quota-count">{{
              store.remainingQuota.value
            }}</span>
            <span v-else class="quota-exhausted">0</span>
            次提问
          </div>

          <form class="question-bar" data-test="question-bar" @submit.prevent="onSendQuestion">
            <textarea
              ref="questionInput"
              v-model="store.questionDraft.value"
              class="question-input"
              rows="2"
              maxlength="500"
              placeholder="输入问题（最多 500 字），Enter 发送，Shift+Enter 换行"
              :disabled="store.sendingQuestion.value || store.remainingQuota.value === 0"
              data-test="question-input"
              @keydown="onKeydownEnter"
            ></textarea>
            <button
              type="submit"
              class="btn primary"
              :disabled="
                store.sendingQuestion.value ||
                !store.questionDraft.value.trim() ||
                store.remainingQuota.value === 0
              "
              data-test="send-question"
            >
              {{ store.sendingQuestion.value ? '回答中…' : '发送' }}
            </button>
          </form>
        </div>
      </template>
    </main>
  </div>
</template>

<style scoped>
.workspace {
  display: flex;
  min-height: 100vh;
}
.sidebar {
  width: 320px;
  flex-shrink: 0;
  border-right: 1px solid #e2e8f0;
  display: flex;
  flex-direction: column;
  background: #f8fafc;
}
.sidebar-header {
  padding: 12px;
  border-bottom: 1px solid #e2e8f0;
}
.create-form {
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.create-form label {
  font-size: 12px;
  color: #64748b;
}
.create-form input,
.feedback-comment {
  padding: 6px 8px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 14px;
}
.session-list {
  list-style: none;
  margin: 0;
  padding: 8px;
  overflow-y: auto;
  flex: 1;
}
.session-list li.active .session-item {
  background: #e0f2fe;
}
.session-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  width: 100%;
  text-align: left;
  padding: 10px;
  border: none;
  background: transparent;
  border-radius: 8px;
  cursor: pointer;
}
.session-item:hover {
  background: #eef2f7;
}
.session-title {
  font-weight: 600;
}
.session-meta {
  font-size: 12px;
  color: #64748b;
}
.pager {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 8px;
  font-size: 13px;
}
.sidebar-footer {
  padding: 12px;
  border-top: 1px solid #e2e8f0;
}
.admin-nav {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 10px;
}
.admin-nav .btn {
  width: 100%;
}
.history {
  flex: 1;
  padding: 16px 24px;
  overflow-y: auto;
}
.history-header {
  display: flex;
  align-items: baseline;
  gap: 12px;
  border-bottom: 1px solid #e2e8f0;
  padding-bottom: 8px;
}
.history-count {
  color: #64748b;
  font-size: 13px;
}
.message-list {
  max-width: 760px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px 0;
}
.message {
  display: flex;
}
.message.user {
  justify-content: flex-end;
}
.message.user .bubble {
  background: #2563eb;
  color: #fff;
}
.bubble {
  max-width: 75%;
  background: #f1f5f9;
  border-radius: 10px;
  padding: 10px 12px;
}
.content {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
}
.status-badge {
  color: #b45309;
  font-size: 13px;
}
.feedback {
  margin-top: 8px;
  border-top: 1px solid rgba(0, 0, 0, 0.08);
  padding-top: 6px;
}
.feedback-row {
  display: flex;
  gap: 8px;
  align-items: center;
}
.feedback button {
  border: 1px solid #cbd5e1;
  background: #fff;
  border-radius: 6px;
  padding: 4px 8px;
  font-size: 13px;
  cursor: pointer;
}
.feedback button.active {
  border-color: #2563eb;
  background: #eff6ff;
}
.feedback button.link {
  border: none;
  background: none;
  color: #2563eb;
  padding: 2px 0;
}
.feedback-edit {
  margin-top: 6px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.feedback-comment {
  width: 100%;
  box-sizing: border-box;
  resize: vertical;
  min-height: 52px;
}
.feedback-comment-view {
  margin: 6px 0 0;
  font-size: 13px;
  color: #475569;
  white-space: pre-wrap;
}
.rating-chip {
  font-size: 12px;
  padding: 2px 8px;
  border-radius: 999px;
}
.rating-chip.like {
  background: #dcfce7;
  color: #166534;
}
.rating-chip.dislike {
  background: #fee2e2;
  color: #991b1b;
}
.btn {
  border: 1px solid #cbd5e1;
  background: #fff;
  border-radius: 6px;
  padding: 6px 12px;
  cursor: pointer;
  font-size: 14px;
}
.btn.primary {
  background: #2563eb;
  color: #fff;
  border-color: #2563eb;
}
.btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.error {
  color: #b91c1c;
  font-size: 13px;
}
.error.panel {
  padding: 12px;
  background: #fef2f2;
  border-radius: 8px;
}
.hint,
.empty {
  color: #64748b;
  text-align: center;
  padding: 32px 12px;
  font-size: 14px;
}
.load-more {
  text-align: center;
}
.stream-panel {
  max-width: 760px;
  margin: 0 auto;
  padding: 12px 0;
  border-top: 1px solid #e2e8f0;
}
.stream-draft {
  background: #eff6ff;
  border-radius: 10px;
  padding: 10px 12px;
  margin-bottom: 8px;
}
.stream-caret {
  display: inline-block;
  width: 0.6em;
  color: #2f80ed;
  animation: caret-blink 0.9s steps(1) infinite;
  margin-left: 2px;
}
@keyframes caret-blink {
  0%,
  49% {
    opacity: 1;
  }
  50%,
  100% {
    opacity: 0;
  }
}
.stream-sources {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.source-item {
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 8px 10px;
  font-size: 13px;
}
.intent-tag {
  display: inline-block;
  margin-top: 6px;
  padding: 2px 8px;
  font-size: 12px;
  color: #6b7280;
  background: #f1f5f9;
  border-radius: 999px;
}
.route-note {
  margin-top: 6px;
  font-size: 12px;
  color: #64748b;
}
.suggestions {
  margin-top: 8px;
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px;
}
.suggestions-label {
  font-size: 12px;
  color: #6b7280;
}
.suggestion-chip {
  border: 1px solid #2563eb;
  color: #2563eb;
  background: #eff6ff;
  border-radius: 999px;
  padding: 4px 10px;
  font-size: 13px;
  cursor: pointer;
}
.suggestion-chip:hover {
  background: #dbeafe;
}
.source-key {
  font-weight: 600;
  color: #2563eb;
  margin-right: 6px;
}
.source-name {
  font-weight: 600;
}
.source-heading {
  color: #64748b;
  margin-left: 6px;
}
.source-snippet {
  margin: 4px 0 0;
  color: #475569;
  white-space: pre-wrap;
}
.question-bar {
  max-width: 760px;
  margin: 12px auto 0;
  display: flex;
  gap: 8px;
  align-items: flex-end;
}
.quota-hint {
  max-width: 760px;
  margin: 8px auto 0;
  font-size: 13px;
  color: #64748b;
}
.quota-count {
  font-weight: 600;
  color: #2563eb;
}
.quota-exhausted {
  font-weight: 600;
  color: #dc2626;
}
.question-input {
  flex: 1;
  resize: vertical;
  padding: 8px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  font-size: 14px;
  font-family: inherit;
}
.question-input:disabled {
  background: #f1f5f9;
}
@media (max-width: 720px) {
  .workspace {
    flex-direction: column;
  }
  .sidebar {
    width: 100%;
    max-height: 40vh;
  }
  .history {
    padding: 12px;
  }
}
</style>
