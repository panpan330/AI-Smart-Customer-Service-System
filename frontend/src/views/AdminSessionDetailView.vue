<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import AdminShell from '../components/layout/AdminShell.vue'
import BaseBadge from '../components/ui/BaseBadge.vue'
import BaseBanner from '../components/ui/BaseBanner.vue'
import BaseEmpty from '../components/ui/BaseEmpty.vue'
import BaseSkeleton from '../components/ui/BaseSkeleton.vue'
import type { ChatMessage } from '../types'
import { useAdminStatsStore } from '../stores/adminStats'

const route = useRoute()
const store = useAdminStatsStore()

const sessionId = String(route.params.session_id)
const messages = ref<ChatMessage[]>([])
const messagesError = ref<string | null>(null)
const messagesLoading = ref(false)

function formatTime(iso: string | null): string {
  if (!iso) return '-'
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(iso))
}

function roleLabel(role: string): string {
  return role === 'assistant' ? '助手' : '用户'
}

// 会话状态仅做展示层本地化，未映射的状态原样显示
const SESSION_STATUS_LABELS: Record<string, string> = {
  active: '进行中',
  closed: '已结束',
  archived: '已归档',
}

function sessionStatusLabel(status: string): string {
  return SESSION_STATUS_LABELS[status] ?? status
}

async function loadMessages(): Promise<void> {
  messagesLoading.value = true
  messagesError.value = null
  const page = await store.loadSessionMessages(sessionId)
  messagesLoading.value = false
  if (!page) {
    messagesError.value = '加载消息失败'
    return
  }
  messages.value = page.items
}

onMounted(() => {
  void store.loadSessionDetail(sessionId)
  void loadMessages()
})

onUnmounted(() => {
  store.clear()
})
</script>

<template>
  <AdminShell
    active-key="sessions"
    :title="store.activeSession.value?.title ?? '会话详情'"
    back-to="/admin/sessions"
  >
    <section v-if="store.activeSession.value" class="admin-meta" data-test="session-detail-meta">
      <span>用户：<span class="admin-meta__value">{{ store.activeSession.value.user.account ?? 'N/A' }}</span></span>
      <span>状态：<span class="admin-meta__value">{{ sessionStatusLabel(store.activeSession.value.status) }}</span></span>
      <span>消息数：<span class="admin-meta__value tabular-nums">{{ store.activeSession.value.message_count }}</span></span>
      <span>创建：<span class="admin-meta__value tabular-nums">{{ formatTime(store.activeSession.value.created_at) }}</span></span>
    </section>

    <BaseBanner v-if="messagesError" variant="error" data-test="messages-error">
      {{ messagesError }}
    </BaseBanner>

    <div
      v-else-if="messagesLoading && messages.length === 0"
      class="admin-table-wrap admin-skeleton"
      aria-hidden="true"
    >
      <BaseSkeleton v-for="i in 6" :key="i" variant="text" style="height: 14px" />
    </div>

    <BaseEmpty v-else-if="messages.length === 0" data-test="messages-empty" title="暂无消息" />

    <section v-else class="admin-panel admin-msg-list" data-test="messages">
      <article
        v-for="m in messages"
        :key="m.id"
        class="admin-msg"
        :class="`admin-msg--${m.role}`"
        data-test="message"
      >
        <header class="admin-msg__head">
          <BaseBadge :variant="m.role === 'assistant' ? 'accent' : 'neutral'">
            {{ roleLabel(m.role) }}
          </BaseBadge>
          <span class="admin-msg__time tabular-nums">{{ formatTime(m.created_at) }}</span>
        </header>
        <p class="admin-msg__content">{{ m.content }}</p>
        <p v-if="m.intent" class="admin-msg__extra">意图：{{ m.intent }}</p>
        <ul v-if="m.suggestions.length" class="admin-msg__suggestions">
          <li v-for="s in m.suggestions" :key="s">{{ s }}</li>
        </ul>
      </article>
    </section>
  </AdminShell>
</template>

<style scoped>
.admin-meta {
  margin-bottom: 16px;
}

/* 消息历史：面板内按行分隔，角色以徽章 + 轻底色区分，不做聊天气泡 */
.admin-msg-list {
  overflow: hidden;
}

.admin-msg {
  padding: 14px 16px;
  border-bottom: 1px solid var(--border);
}

.admin-msg:last-child {
  border-bottom: none;
}

.admin-msg--assistant {
  background: #f7f9f8;
}

.admin-msg__head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}

.admin-msg__time {
  margin-left: auto;
  font-size: 12px;
  color: var(--text-3);
}

.admin-msg__content {
  font-size: 14px;
  white-space: pre-wrap;
  word-break: break-word;
}

.admin-msg__extra {
  margin-top: 6px;
  font-size: 12px;
  color: var(--text-3);
}

.admin-msg__suggestions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 0;
  margin-top: 8px;
  list-style: none;
}

.admin-msg__suggestions li {
  padding: 1px 10px;
  border-radius: var(--radius-pill);
  background: var(--surface-2);
  font-size: 12px;
  color: var(--text-2);
}
</style>
