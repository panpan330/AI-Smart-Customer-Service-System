<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import type { ChatMessage } from '../types'
import { useAdminStatsStore } from '../stores/adminStats'

const route = useRoute()
const router = useRouter()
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
  <div class="admin-page" data-test="admin-session-detail">
    <header class="page-header">
      <button type="button" class="back" @click="router.push('/admin/sessions')" data-test="back">
        返回
      </button>
      <h1 data-test="admin-session-detail-title">{{ store.activeSession.value?.title ?? '会话详情' }}</h1>
    </header>

    <section v-if="store.activeSession.value" class="detail-meta" data-test="session-detail-meta">
      <span>用户：{{ store.activeSession.value.user.account ?? 'N/A' }}</span>
      <span>状态：{{ store.activeSession.value.status }}</span>
      <span>消息数：{{ store.activeSession.value.message_count }}</span>
      <span>创建：{{ formatTime(store.activeSession.value.created_at) }}</span>
    </section>

    <section class="messages" v-if="messagesError" data-test="messages-error">
      {{ messagesError }}
    </section>

    <div v-else-if="messagesLoading && messages.length === 0" class="list-loading">加载中…</div>

    <div v-else-if="messages.length === 0" class="list-empty" data-test="messages-empty">暂无消息</div>

    <section v-else class="messages" data-test="messages">
      <article v-for="m in messages" :key="m.id" class="message" :class="m.role" data-test="message">
        <div class="message-head">
          <span class="role">{{ roleLabel(m.role) }}</span>
          <span class="time">{{ formatTime(m.created_at) }}</span>
        </div>
        <p class="content">{{ m.content }}</p>
        <p v-if="m.intent" class="intent">意图：{{ m.intent }}</p>
        <ul v-if="m.suggestions.length" class="suggestions">
          <li v-for="s in m.suggestions" :key="s">{{ s }}</li>
        </ul>
      </article>
    </section>
  </div>
</template>

<style scoped>
.admin-page {
  padding: 24px;
  max-width: 820px;
  margin: 0 auto;
}
.page-header {
  display: flex;
  align-items: center;
  gap: 12px;
}
.page-header h1 {
  margin: 0 0 16px;
  font-size: 20px;
}
.page-header .back {
  margin-bottom: 16px;
}
button {
  padding: 6px 14px;
  border: 1px solid #2563eb;
  background: #fff;
  color: #2563eb;
  border-radius: 6px;
  cursor: pointer;
}
.detail-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
  margin-bottom: 16px;
  font-size: 13px;
  color: #666;
}
.messages {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.message {
  border: 1px solid #edf0f3;
  border-radius: 8px;
  padding: 12px;
}
.message.assistant {
  background: #f7fafd;
}
.message-head {
  display: flex;
  justify-content: space-between;
  margin-bottom: 6px;
  font-size: 12px;
  color: #888;
}
.message .content {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
}
.message .intent {
  font-size: 12px;
  color: #666;
  margin: 6px 0 0;
}
.message .suggestions {
  margin: 8px 0 0;
  padding-left: 18px;
  font-size: 12px;
  color: #555;
}
.list-loading,
.list-empty,
.messages-error {
  color: #888;
  padding: 24px;
  text-align: center;
}
.messages-error {
  color: #b91c1c;
}
</style>
