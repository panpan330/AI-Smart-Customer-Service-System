<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'

import { useAdminStatsStore } from '../stores/adminStats'

const router = useRouter()
const store = useAdminStatsStore()

function formatTime(iso: string | null): string {
  if (!iso) return '-'
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(iso))
}

async function applyFilter(): Promise<void> {
  await store.loadSessions(1)
}

function resetFilter(): void {
  store.sessionsIntent.value = undefined
  store.sessionsHasDislike.value = undefined
  void store.loadSessions(1)
}

function nextPage(): void {
  if (store.sessionsMeta.value && store.sessionsPage.value < store.sessionsMeta.value.total_pages) {
    void store.loadSessions(store.sessionsPage.value + 1)
  }
}

function prevPage(): void {
  if (store.sessionsPage.value > 1) {
    void store.loadSessions(store.sessionsPage.value - 1)
  }
}

function openDetail(id: string): void {
  void router.push(`/admin/sessions/${id}`)
}

onMounted(() => {
  void store.loadSessions(1)
})

onUnmounted(() => {
  store.clear()
})
</script>

<template>
  <div class="admin-page" data-test="admin-sessions">
    <header class="page-header">
      <h1 data-test="admin-sessions-title">会话列表</h1>
    </header>

    <section class="filters">
      <label>
        意图
        <input v-model="store.sessionsIntent.value" placeholder="如 complaint" data-test="intent-filter" />
      </label>
      <label>
        含踩
        <select v-model="store.sessionsHasDislike.value" data-test="dislike-filter">
          <option :value="undefined">全部</option>
          <option :value="true">仅含踩</option>
          <option :value="false">不含踩</option>
        </select>
      </label>
      <button type="button" @click="applyFilter" data-test="apply-filter">筛选</button>
      <button type="button" class="ghost" @click="resetFilter" data-test="reset-filter">重置</button>
    </section>

    <section class="list-error" v-if="store.sessionsError.value" data-test="sessions-error">
      {{ store.sessionsError.value }}
    </section>

    <div v-else-if="store.sessionsLoading.value && store.sessions.value.length === 0" class="list-loading">
      加载中…
    </div>

    <div v-else-if="store.sessions.value.length === 0" class="list-empty" data-test="sessions-empty">
      暂无会话
    </div>

    <table v-else class="data-table">
      <thead>
        <tr>
          <th>标题</th>
          <th>用户</th>
          <th>状态</th>
          <th>消息数</th>
          <th>意图</th>
          <th>含踩</th>
          <th>最近消息</th>
          <th>创建时间</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="s in store.sessions.value"
          :key="s.id"
          class="clickable"
          @click="openDetail(s.id)"
          data-test="session-row"
        >
          <td>{{ s.title }}</td>
          <td>{{ s.user.account ?? 'N/A' }}</td>
          <td>{{ s.status }}</td>
          <td>{{ s.message_count }}</td>
          <td>{{ s.intent ?? '-' }}</td>
          <td>{{ s.has_dislike ? '是' : '否' }}</td>
          <td>{{ formatTime(s.last_message_at) }}</td>
          <td>{{ formatTime(s.created_at) }}</td>
        </tr>
      </tbody>
    </table>

    <nav class="pager" v-if="store.sessionsMeta.value" data-test="pager">
      <button type="button" :disabled="store.sessionsPage.value <= 1" @click="prevPage">上一页</button>
      <span>第 {{ store.sessionsPage.value }} / {{ store.sessionsMeta.value.total_pages }} 页</span>
      <button
        type="button"
        :disabled="store.sessionsPage.value >= store.sessionsMeta.value.total_pages"
        @click="nextPage"
      >
        下一页
      </button>
    </nav>
  </div>
</template>

<style scoped>
.admin-page {
  padding: 24px;
  max-width: 1080px;
  margin: 0 auto;
}
.page-header h1 {
  margin: 0 0 16px;
  font-size: 22px;
}
.filters {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 16px;
  flex-wrap: wrap;
}
.filters label {
  display: flex;
  flex-direction: column;
  font-size: 12px;
  color: #666;
  gap: 4px;
}
.filters input,
.filters select {
  padding: 6px 8px;
  border: 1px solid #ddd;
  border-radius: 6px;
}
button {
  padding: 6px 14px;
  border: 1px solid #2563eb;
  background: #2563eb;
  color: #fff;
  border-radius: 6px;
  cursor: pointer;
}
button.ghost {
  background: #fff;
  color: #2563eb;
}
button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.data-table th,
.data-table td {
  padding: 9px 10px;
  border-bottom: 1px solid #eef1f4;
  text-align: left;
}
.data-table th {
  color: #666;
  font-weight: 600;
  background: #f7f9fb;
}
.clickable {
  cursor: pointer;
}
.clickable:hover {
  background: #f0f6ff;
}
.list-error {
  color: #b91c1c;
  padding: 12px;
  background: #fef2f2;
  border-radius: 8px;
}
.list-loading,
.list-empty {
  color: #888;
  padding: 24px;
  text-align: center;
}
.pager {
  display: flex;
  align-items: center;
  gap: 12px;
  justify-content: center;
  margin-top: 16px;
}
</style>
