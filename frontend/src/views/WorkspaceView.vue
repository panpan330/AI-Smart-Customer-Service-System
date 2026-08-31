<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  PhBookOpen,
  PhBooks,
  PhChartLineUp,
  PhChatsCircle,
  PhList,
  PhPaperPlaneRight,
  PhPlus,
  PhPulse,
  PhSignOut,
  PhStop,
  PhThumbsDown,
  PhThumbsUp,
  PhX,
} from '@phosphor-icons/vue'

import CitationList from '../components/chat/CitationList.vue'
import MessageContent from '../components/chat/MessageContent.vue'
import SuggestionChips from '../components/chat/SuggestionChips.vue'
import BaseBadge from '../components/ui/BaseBadge.vue'
import BaseBanner from '../components/ui/BaseBanner.vue'
import BaseButton from '../components/ui/BaseButton.vue'
import BaseEmpty from '../components/ui/BaseEmpty.vue'
import BasePager from '../components/ui/BasePager.vue'
import BaseSkeleton from '../components/ui/BaseSkeleton.vue'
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
const mobileNavOpen = ref(false)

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

function statusBadgeVariant(status: string): 'warning' | 'danger' | 'neutral' {
  const key = status.toLowerCase()
  if (key === 'failed' || key === 'cancelled') return 'danger'
  if (key === 'pending' || key === 'streaming') return 'warning'
  return 'neutral'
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
    mobileNavOpen.value = false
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

function onStopAnswer(): void {
  store.abortAnswer()
}

function onKeydownEnter(event: KeyboardEvent): void {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    onSendQuestion()
  }
}

function openSessionFromList(id: string): void {
  mobileNavOpen.value = false
  void router.push(`/sessions/${id}`)
}

function go(path: string): void {
  mobileNavOpen.value = false
  void router.push(path)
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
    <div
      v-show="mobileNavOpen"
      class="workspace-scrim"
      aria-hidden="true"
      @click="mobileNavOpen = false"
    ></div>

    <aside
      id="workspace-sidebar"
      class="sidebar"
      :class="{ 'sidebar--open': mobileNavOpen }"
    >
      <div class="sidebar-brand">
        <span class="sidebar-brand__mark"><PhChatsCircle :size="18" /></span>
        <span class="sidebar-brand__text">
          <span class="sidebar-brand__name">AI 智能客服</span>
          <span class="sidebar-brand__sub">客服工作台</span>
        </span>
        <button
          type="button"
          class="sidebar-close"
          aria-label="关闭菜单"
          @click="mobileNavOpen = false"
        >
          <PhX :size="18" />
        </button>
      </div>

      <div class="sidebar-new">
        <BaseButton variant="primary" block data-test="new-session" @click="showCreateForm = !showCreateForm">
          <PhPlus :size="16" />
          新建会话
        </BaseButton>
        <form v-if="showCreateForm" class="create-form" @submit.prevent="onCreate">
          <div class="field">
            <label class="field-label" for="session-title">会话标题（可选）</label>
            <input
              id="session-title"
              v-model="newTitle"
              class="field-input"
              maxlength="200"
              placeholder="例如：退换货咨询"
              data-test="session-title"
            />
          </div>
          <BaseButton
            type="submit"
            variant="secondary"
            size="sm"
            :loading="store.creatingSession.value"
            data-test="create-submit"
          >
            {{ store.creatingSession.value ? '创建中…' : '创建' }}
          </BaseButton>
          <BaseBanner v-if="store.createError.value" variant="error" data-test="create-error">
            {{ store.createError.value }}
          </BaseBanner>
        </form>
      </div>

      <div v-if="store.sessionsLoading.value" class="session-skeleton" aria-hidden="true">
        <BaseSkeleton v-for="i in 4" :key="i" variant="text" style="height: 30px" />
      </div>
      <BaseBanner
        v-else-if="store.sessionsError.value"
        variant="error"
        class="sidebar-note"
        data-test="sessions-error"
      >
        {{ store.sessionsError.value }}
      </BaseBanner>
      <ul v-else-if="store.sessions.value.length > 0" class="session-list">
        <li
          v-for="s in store.sessions.value"
          :key="s.id"
          :class="{ active: s.id === store.activeSessionId.value }"
        >
          <button
            type="button"
            class="session-item"
            data-test="session-item"
            @click="openSessionFromList(s.id)"
          >
            <span class="session-title">{{ s.title }}</span>
            <span class="session-meta">
              {{ s.message_count }} 条 · {{ formatTime(s.last_message_at) }}
            </span>
          </button>
        </li>
      </ul>
      <BaseEmpty
        v-else
        class="sidebar-note"
        data-test="sessions-empty"
        title="还没有会话，点击“新建会话”开始"
      />

      <BasePager
        v-if="store.sessionsMeta.value && store.sessionsMeta.value.total_pages > 1"
        class="sidebar-pager"
        data-test="sessions-pager"
        :page="store.sessionsPage.value"
        :total-pages="store.sessionsMeta.value.total_pages"
        @change="(page: number) => store.loadSessions(page)"
      />

      <footer class="sidebar-footer">
        <nav v-if="auth.user.value?.role === 'admin'" class="admin-nav" data-test="admin-nav" aria-label="管理控制台">
          <span class="admin-nav__label">管理控制台</span>
          <button type="button" class="nav-link" @click="go('/admin/metrics')">
            <PhChartLineUp :size="18" />
            指标概览
          </button>
          <button type="button" class="nav-link" @click="go('/admin/sessions')">
            <PhChatsCircle :size="18" />
            会话列表
          </button>
          <button type="button" class="nav-link" @click="go('/admin/feedback')">
            <PhThumbsUp :size="18" />
            反馈列表
          </button>
          <button type="button" class="nav-link" @click="go('/admin/knowledge-bases')">
            <PhBooks :size="18" />
            知识库管理
          </button>
        </nav>
        <button type="button" class="nav-link" data-test="status-link" @click="go('/status')">
          <PhPulse :size="18" />
          系统状态
        </button>
        <div class="sidebar-user">
          <span class="sidebar-user__account" :title="auth.user.value?.email ?? auth.user.value?.phone ?? ''">
            {{ auth.user.value?.email ?? auth.user.value?.phone ?? '未登录' }}
          </span>
          <button type="button" class="nav-link nav-link--logout" data-test="logout" @click="onLogout">
            <PhSignOut :size="18" />
            退出登录
          </button>
        </div>
      </footer>
    </aside>

    <main class="workspace-main">
      <header class="workspace-header">
        <button
          type="button"
          class="workspace-menu-btn"
          :aria-expanded="mobileNavOpen"
          aria-controls="workspace-sidebar"
          aria-label="打开会话菜单"
          @click="mobileNavOpen = !mobileNavOpen"
        >
          <PhList :size="20" />
        </button>
        <div class="workspace-header__title" v-if="store.activeSession.value">
          <h2 data-test="session-title-display">{{ store.activeSession.value.title }}</h2>
          <span class="workspace-header__count">共 {{ store.activeSession.value.message_count }} 条消息</span>
        </div>
        <div class="workspace-header__title" v-else>
          <h2>客服工作台</h2>
        </div>
      </header>

      <div v-if="!store.activeSessionId.value" class="workspace-empty" data-test="workspace-empty">
        <BaseEmpty
          title="选择或创建一个会话开始"
          description="在左侧选择历史会话，或新建会话向 AI 客服提问"
        >
          <template #icon>
            <PhChatsCircle :size="22" />
          </template>
        </BaseEmpty>
      </div>

      <template v-else>
        <div class="message-scroll">
          <div class="message-flow">
            <BaseBanner v-if="store.messagesError.value" variant="error" data-test="messages-error">
              {{ store.messagesError.value }}
            </BaseBanner>

            <div v-else-if="store.messagesLoading.value" class="msg-skeleton" aria-hidden="true">
              <div class="msg-skeleton__user">
                <BaseSkeleton variant="block" style="height: 40px; width: 55%; margin-left: auto" />
              </div>
              <BaseSkeleton variant="block" style="height: 96px" />
            </div>

            <template v-else>
              <div v-if="store.hasMore.value" class="load-more">
                <BaseButton
                  variant="ghost"
                  size="sm"
                  :loading="store.loadingMore.value"
                  data-test="load-more"
                  @click="onLoadMore"
                >
                  {{ store.loadingMore.value ? '加载中…' : '加载更多' }}
                </BaseButton>
              </div>

              <div
                v-for="m in store.messages.value"
                :key="m.id"
                class="msg"
                :class="`msg--${m.role}`"
                data-test="message"
              >
                <!-- 用户问题：紧凑轻量气泡，与助手内容流区分 -->
                <template v-if="m.role === 'user'">
                  <div class="msg-user">
                    <p class="msg-user__text">{{ m.content }}</p>
                  </div>
                  <BaseBadge
                    v-if="intentLabel(m.intent)"
                    class="msg-intent"
                    variant="neutral"
                    data-test="message-intent"
                  >
                    {{ intentLabel(m.intent) }}
                  </BaseBadge>
                </template>

                <!-- 助手回答：可阅读的内容流，不用大气泡 -->
                <template v-else>
                  <BaseBadge
                    v-if="m.status !== 'completed'"
                    class="msg-status"
                    :variant="statusBadgeVariant(m.status)"
                    data-test="message-status"
                  >
                    {{ statusLabel(m.status) }}
                  </BaseBadge>

                  <MessageContent v-if="m.status === 'completed'" :content="m.content" />

                  <div
                    v-if="m.status === 'completed' && m.citations.length > 0"
                    class="msg-section"
                    data-test="citation-sources"
                  >
                    <CitationList :citations="m.citations" />
                  </div>

                  <SuggestionChips
                    v-if="m.status === 'completed' && m.suggestions.length > 0"
                    class="msg-section"
                    :suggestions="m.suggestions"
                    @select="onSuggestionClick"
                  />

                  <div v-if="m.status === 'completed'" class="feedback" data-test="feedback">
                    <template v-if="m.feedback">
                      <div class="feedback-row">
                        <BaseBadge
                          :variant="m.feedback.rating === 'like' ? 'success' : 'danger'"
                          data-test="feedback-current"
                        >
                          <PhThumbsUp v-if="m.feedback.rating === 'like'" :size="14" />
                          <PhThumbsDown v-else :size="14" />
                          {{ m.feedback.rating === 'like' ? '有帮助' : '需改进' }}
                        </BaseBadge>
                        <button
                          v-if="editingFeedback !== m.id"
                          type="button"
                          class="feedback-link"
                          :disabled="isSaving(m.id)"
                          data-test="edit-feedback"
                          @click="startEdit(m.id)"
                        >
                          修改
                        </button>
                        <button
                          type="button"
                          class="feedback-link"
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
                        class="field-textarea feedback-comment"
                        maxlength="1000"
                        :aria-label="`对消息 ${m.sequence_no} 的反馈说明`"
                        data-test="feedback-comment"
                      ></textarea>
                      <p
                        v-else-if="m.feedback.comment"
                        class="feedback-view"
                        data-test="feedback-comment-display"
                      >
                        {{ m.feedback.comment }}
                      </p>
                      <BaseButton
                        v-if="editingFeedback === m.id"
                        variant="secondary"
                        size="sm"
                        :loading="isSaving(m.id)"
                        data-test="save-feedback"
                        @click="onSaveFeedback(m)"
                      >
                        保存
                      </BaseButton>
                    </template>
                    <template v-else>
                      <div class="feedback-row">
                        <button
                          type="button"
                          class="feedback-vote"
                          :class="{ active: draftRatings[m.id] === 'like' }"
                          :aria-pressed="draftRatings[m.id] === 'like'"
                          :disabled="isSaving(m.id)"
                          data-test="feedback-like"
                          @click="pickRating(m.id, 'like')"
                        >
                          <PhThumbsUp :size="16" />
                          有帮助
                        </button>
                        <button
                          type="button"
                          class="feedback-vote"
                          :class="{ active: draftRatings[m.id] === 'dislike' }"
                          :aria-pressed="draftRatings[m.id] === 'dislike'"
                          :disabled="isSaving(m.id)"
                          data-test="feedback-dislike"
                          @click="pickRating(m.id, 'dislike')"
                        >
                          <PhThumbsDown :size="16" />
                          需改进
                        </button>
                      </div>
                      <div v-if="draftRatings[m.id]" class="feedback-edit">
                        <textarea
                          v-model="draftComments[m.id]"
                          class="field-textarea feedback-comment"
                          maxlength="1000"
                          placeholder="可选反馈说明（最多 1000 字）"
                          :aria-label="`对消息 ${m.sequence_no} 的反馈说明`"
                          data-test="feedback-comment"
                        ></textarea>
                        <BaseButton
                          variant="secondary"
                          size="sm"
                          :loading="isSaving(m.id)"
                          data-test="save-feedback"
                          @click="onSaveFeedback(m)"
                        >
                          保存
                        </BaseButton>
                      </div>
                    </template>
                    <p v-if="feedbackError" class="feedback-error" data-test="feedback-error">
                      {{ feedbackError }}
                    </p>
                  </div>
                </template>
              </div>

              <!-- 流式回答：等待意图/路由 → 内容流式生成 → 引用/建议渐现 -->
              <div
                v-if="store.streamPhase.value !== 'idle'"
                class="stream-panel"
                data-test="stream-panel"
              >
                <div
                  v-if="intentLabel(store.streamIntent.value) || store.streamRoute.value.length || store.streamPhase.value === 'streaming'"
                  class="stream-status"
                >
                  <BaseBadge
                    v-if="intentLabel(store.streamIntent.value)"
                    variant="neutral"
                    data-test="stream-intent"
                  >
                    {{ intentLabel(store.streamIntent.value) }}
                  </BaseBadge>
                  <span
                    v-if="store.streamRoute.value.length"
                    class="stream-route"
                    data-test="stream-route"
                  >
                    知识库：{{ store.streamRoute.value.map((kb) => kb.name).join('、') }}
                  </span>
                  <span v-if="store.streamPhase.value === 'streaming'" class="stream-generating">
                    <PhBookOpen :size="14" />
                    生成中
                  </span>
                </div>

                <div
                  v-if="store.streamedContent.value"
                  data-test="stream-draft"
                  class="stream-body"
                  :class="{ 'stream-body--caret': store.streamPhase.value === 'streaming' }"
                >
                  <MessageContent :content="store.streamedContent.value" />
                  <span
                    v-if="store.streamPhase.value === 'streaming'"
                    class="sr-only"
                    data-test="stream-caret"
                    aria-hidden="true"
                  >▌</span>
                </div>

                <div v-if="store.streamSources.value.length" class="msg-section" data-test="stream-sources">
                  <CitationList :citations="store.streamSources.value" />
                </div>

                <SuggestionChips
                  v-if="store.streamSuggestions.value.length"
                  class="msg-section"
                  :suggestions="store.streamSuggestions.value"
                  @select="onSuggestionClick"
                />

                <BaseBanner v-if="store.answerError.value" variant="error" class="stream-error" data-test="answer-error">
                  {{ store.answerError.value }}
                </BaseBanner>
              </div>
            </template>
          </div>
        </div>

        <div class="composer">
          <div class="composer-inner">
            <p v-if="store.remainingQuota.value !== null" class="quota-hint" data-test="quota-hint">
              今日剩余
              <span v-if="store.remainingQuota.value > 0" class="quota-count">{{ store.remainingQuota.value }}</span>
              <span v-else class="quota-exhausted">0</span>
              次提问
            </p>
            <form class="composer-bar" data-test="question-bar" @submit.prevent="onSendQuestion">
              <textarea
                ref="questionInput"
                v-model="store.questionDraft.value"
                class="composer-input"
                rows="2"
                maxlength="500"
                placeholder="输入问题（最多 500 字），Enter 发送，Shift+Enter 换行"
                :disabled="store.sendingQuestion.value || store.remainingQuota.value === 0"
                data-test="question-input"
                @keydown="onKeydownEnter"
              ></textarea>
              <BaseButton
                v-if="store.sendingQuestion.value"
                type="button"
                variant="secondary"
                class="composer-send"
                aria-label="停止生成"
                @click="onStopAnswer"
              >
                <PhStop :size="16" />
                停止
              </BaseButton>
              <BaseButton
                v-else
                type="submit"
                variant="primary"
                class="composer-send"
                :disabled="!store.questionDraft.value.trim() || store.remainingQuota.value === 0"
                data-test="send-question"
              >
                <PhPaperPlaneRight :size="16" />
                发送
              </BaseButton>
            </form>
          </div>
        </div>
      </template>
    </main>
  </div>
</template>

<style scoped>
.workspace {
  display: flex;
  width: 100%;
  height: 100dvh;
  overflow: hidden;
}

/* ---------------- 移动端抽屉 ---------------- */

.workspace-scrim {
  display: none;
}

/* ---------------- 侧栏 ---------------- */

.sidebar {
  display: flex;
  flex-direction: column;
  width: 288px;
  flex-shrink: 0;
  background: var(--surface);
  border-right: 1px solid var(--border);
}

.sidebar-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--border);
}

.sidebar-brand__mark {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  border-radius: var(--radius-control);
  background: var(--accent);
  color: var(--on-accent);
}

.sidebar-brand__text {
  display: flex;
  flex-direction: column;
  line-height: 1.3;
  min-width: 0;
}

.sidebar-brand__name {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-1);
}

.sidebar-brand__sub {
  font-size: 12px;
  color: var(--text-3);
}

.sidebar-close {
  display: none;
  margin-left: auto;
  place-items: center;
  width: 36px;
  height: 36px;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-control);
  background: var(--surface);
  color: var(--text-1);
  cursor: pointer;
}

.sidebar-new {
  padding: 12px 12px 4px;
}

.create-form {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 10px;
}

.session-skeleton {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  flex: 1;
}

.session-list {
  flex: 1;
  overflow-y: auto;
  list-style: none;
  margin: 0;
  padding: 8px 12px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-height: 0;
}

.session-list .active .session-item {
  background: var(--accent-tint);
  box-shadow: inset 3px 0 0 var(--accent);
  color: var(--accent-active);
}

.session-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  width: 100%;
  padding: 9px 10px;
  border: none;
  border-radius: var(--radius-control);
  background: transparent;
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--dur-fast) var(--ease-out);
}

.session-item:hover {
  background: var(--surface-2);
}

.session-item:focus-visible {
  box-shadow: var(--focus-ring);
}

.session-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 14px;
  font-weight: 500;
  color: var(--text-1);
}

.session-meta {
  font-size: 12px;
  color: var(--text-3);
  font-variant-numeric: tabular-nums;
}

.sidebar-note {
  margin: 8px 12px;
}

.sidebar-pager {
  padding: 4px 0 8px;
}

.sidebar-footer {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 10px 12px 12px;
  border-top: 1px solid var(--border);
}

.admin-nav {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding-bottom: 8px;
  margin-bottom: 6px;
  border-bottom: 1px solid var(--border);
}

.admin-nav__label {
  padding: 4px 10px 6px;
  font-size: 11px;
  color: var(--text-3);
}

.nav-link {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border: none;
  border-radius: var(--radius-control);
  background: transparent;
  font: inherit;
  font-size: 13.5px;
  color: var(--text-2);
  text-align: left;
  cursor: pointer;
  transition:
    background-color var(--dur-fast) var(--ease-out),
    color var(--dur-fast) var(--ease-out);
}

.nav-link:hover {
  background: var(--surface-2);
  color: var(--text-1);
}

.nav-link:focus-visible {
  box-shadow: var(--focus-ring);
}

.sidebar-user {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 6px;
  padding-top: 8px;
  border-top: 1px solid var(--border);
}

.sidebar-user__account {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  color: var(--text-3);
}

/* ---------------- 主区 ---------------- */

.workspace-main {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
  background: var(--bg);
}

.workspace-header {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-shrink: 0;
  min-height: 56px;
  padding: 8px 24px;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
}

.workspace-header__title {
  min-width: 0;
  display: flex;
  align-items: baseline;
  gap: 10px;
}

.workspace-header__title h2 {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 16px;
  font-weight: 600;
  color: var(--text-1);
}

.workspace-header__count {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--text-3);
  font-variant-numeric: tabular-nums;
}

.workspace-menu-btn {
  display: none;
  place-items: center;
  width: 40px;
  height: 40px;
  flex-shrink: 0;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-control);
  background: var(--surface);
  color: var(--text-1);
  cursor: pointer;
}

.workspace-menu-btn:focus-visible {
  box-shadow: var(--focus-ring);
}

.workspace-empty {
  flex: 1;
  display: grid;
  place-items: center;
  min-height: 0;
}

/* ---------------- 消息流 ---------------- */

.message-scroll {
  flex: 1;
  overflow-y: auto;
  min-height: 0;
}

.message-flow {
  display: flex;
  flex-direction: column;
  gap: 20px;
  width: min(720px, 100%);
  margin: 0 auto;
  padding: 24px 24px 16px;
}

.load-more {
  text-align: center;
}

.msg {
  min-width: 0;
}

/* 用户问题：右对齐紧凑气泡 */
.msg-user {
  display: flex;
  justify-content: flex-end;
}

.msg-user__text {
  max-width: 78%;
  padding: 8px 14px;
  border-radius: var(--radius-panel);
  background: var(--accent);
  color: var(--on-accent);
  font-size: 14px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}

.msg-intent {
  margin-top: 4px;
  margin-left: auto;
  width: max-content;
}

.msg-status {
  margin-bottom: 6px;
}

.msg-content {
  font-size: 15px;
  line-height: 1.7;
  color: var(--text-1);
  white-space: pre-wrap;
  word-break: break-word;
}

.msg-section {
  margin-top: 12px;
}

/* 反馈：回答的辅助层级，细分隔线 + 轻量控件 */
.feedback {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--border);
}

.feedback-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.feedback-vote {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 32px;
  padding: 0 12px;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-pill);
  background: var(--surface);
  font: inherit;
  font-size: 13px;
  color: var(--text-2);
  cursor: pointer;
  transition:
    background-color var(--dur-fast) var(--ease-out),
    border-color var(--dur-fast) var(--ease-out),
    color var(--dur-fast) var(--ease-out);
}

.feedback-vote:hover:not(:disabled) {
  background: var(--surface-2);
}

.feedback-vote.active {
  border-color: var(--accent);
  background: var(--accent-tint);
  color: var(--accent-active);
}

.feedback-vote:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.feedback-vote:focus-visible {
  box-shadow: var(--focus-ring);
}

.feedback-link {
  padding: 2px 4px;
  border: none;
  background: none;
  font: inherit;
  font-size: 13px;
  color: var(--accent);
  cursor: pointer;
}

.feedback-link:hover {
  color: var(--accent-hover);
  text-decoration: underline;
  text-underline-offset: 2px;
}

.feedback-link:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.feedback-link:focus-visible {
  box-shadow: var(--focus-ring);
  border-radius: 4px;
}

.feedback-edit {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
  margin-top: 8px;
}

.feedback-comment {
  width: 100%;
  min-height: 60px;
  resize: vertical;
}

.feedback-view {
  margin: 8px 0 0;
  font-size: 13px;
  color: var(--text-2);
  white-space: pre-wrap;
}

.feedback-error {
  margin: 8px 0 0;
  font-size: 13px;
  color: var(--danger);
}

.msg-skeleton {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.msg-skeleton__user {
  display: flex;
  justify-content: flex-end;
}

/* ---------------- 流式回答 ---------------- */

.stream-panel {
  padding: 12px 14px;
  border: 1px solid var(--accent-tint-border);
  border-radius: var(--radius-panel);
  background: var(--surface);
}

.stream-status {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 8px;
}

.stream-route {
  font-size: 12px;
  color: var(--text-3);
}

.stream-generating {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-left: auto;
  font-size: 12px;
  color: var(--accent-active);
}

/* 流式光标：附着在最后一个段落末尾；测试用 sr-only 占位节点定位 */
.stream-body--caret :deep(p:last-of-type)::after {
  content: '▌';
  margin-left: 2px;
  color: var(--accent);
  animation: stream-caret-blink 0.9s steps(1) infinite;
}

@keyframes stream-caret-blink {
  0%,
  49% {
    opacity: 1;
  }
  50%,
  100% {
    opacity: 0;
  }
}

.stream-error {
  margin-top: 10px;
}

/* ---------------- 输入区 ---------------- */

.composer {
  flex-shrink: 0;
  border-top: 1px solid var(--border);
  background: var(--surface);
}

.composer-inner {
  width: min(720px, 100%);
  margin: 0 auto;
  padding: 10px 24px 14px;
}

.quota-hint {
  margin-bottom: 6px;
  font-size: 12px;
  color: var(--text-3);
  font-variant-numeric: tabular-nums;
}

.quota-count {
  font-weight: 600;
  color: var(--accent-active);
}

.quota-exhausted {
  font-weight: 600;
  color: var(--danger);
}

.composer-bar {
  display: flex;
  align-items: flex-end;
  gap: 10px;
}

.composer-input {
  flex: 1;
  min-width: 0;
  padding: 10px 12px;
  font: inherit;
  font-size: 14px;
  line-height: 1.5;
  color: var(--text-1);
  background: var(--surface);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-control);
  resize: none;
  transition: border-color var(--dur-fast) var(--ease-out);
}

.composer-input::placeholder {
  color: var(--text-3);
}

.composer-input:focus-visible {
  border-color: var(--accent);
  box-shadow: var(--focus-ring);
}

.composer-input:disabled {
  background: var(--surface-2);
  color: var(--text-3);
  cursor: not-allowed;
}

.composer-send {
  flex-shrink: 0;
}

/* ---------------- 移动端 ---------------- */

@media (max-width: 960px) {
  .workspace-scrim {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 30;
    background: rgba(27, 32, 39, 0.4);
  }

  .sidebar {
    position: fixed;
    top: 0;
    bottom: 0;
    left: 0;
    z-index: 31;
    width: min(320px, 86vw);
    transform: translateX(-100%);
    transition: transform 200ms var(--ease-out);
  }

  .sidebar--open {
    transform: translateX(0);
    box-shadow: var(--shadow-raised);
  }

  .sidebar-close {
    display: grid;
  }

  .workspace-header {
    padding: 8px 16px;
  }

  .workspace-menu-btn {
    display: grid;
  }

  .message-flow {
    padding: 16px 16px 8px;
  }

  .composer-inner {
    padding: 8px 16px 12px;
  }
}
</style>
