<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'

import { useAdminStatsStore } from '../stores/adminStats'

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

function applyFilter(): void {
  void store.loadFeedback(1)
}

function nextPage(): void {
  if (store.feedbackMeta.value && store.feedbackPage.value < store.feedbackMeta.value.total_pages) {
    void store.loadFeedback(store.feedbackPage.value + 1)
  }
}

function prevPage(): void {
  if (store.feedbackPage.value > 1) {
    void store.loadFeedback(store.feedbackPage.value - 1)
  }
}

onMounted(() => {
  void store.loadFeedback(1)
})

onUnmounted(() => {
  store.clear()
})
</script>

<template>
  <div class="admin-page" data-test="admin-feedback">
    <header class="page-header">
      <h1 data-test="admin-feedback-title">反馈列表</h1>
    </header>

    <section class="filters">
      <label>
        评分
        <select v-model="store.feedbackRating.value" data-test="rating-filter" @change="applyFilter">
          <option value="">全部</option>
          <option value="like">赞</option>
          <option value="dislike">踩</option>
        </select>
      </label>
    </section>

    <section class="list-error" v-if="store.feedbackError.value" data-test="feedback-error">
      {{ store.feedbackError.value }}
    </section>

    <div v-else-if="store.feedbackLoading.value && store.feedbacks.value.length === 0" class="list-loading">
      加载中…
    </div>

    <div v-else-if="store.feedbacks.value.length === 0" class="list-empty" data-test="feedback-empty">
      暂无反馈
    </div>

    <table v-else class="data-table">
      <thead>
        <tr>
          <th>评分</th>
          <th>用户</th>
          <th>问题</th>
          <th>回答摘要</th>
          <th>引用数</th>
          <th>评语</th>
          <th>时间</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="f in store.feedbacks.value" :key="f.id" data-test="feedback-row">
          <td>{{ f.rating === 'like' ? '赞' : '踩' }}</td>
          <td>{{ f.user.account ?? 'N/A' }}</td>
          <td>{{ f.question_summary ?? '-' }}</td>
          <td>{{ f.answer_summary ?? '-' }}</td>
          <td>{{ f.citation_count }}</td>
          <td>{{ f.comment ?? '-' }}</td>
          <td>{{ formatTime(f.created_at) }}</td>
        </tr>
      </tbody>
    </table>

    <nav class="pager" v-if="store.feedbackMeta.value" data-test="pager">
      <button type="button" :disabled="store.feedbackPage.value <= 1" @click="prevPage">上一页</button>
      <span>第 {{ store.feedbackPage.value }} / {{ store.feedbackMeta.value.total_pages }} 页</span>
      <button
        type="button"
        :disabled="store.feedbackPage.value >= store.feedbackMeta.value.total_pages"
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
}
.filters label {
  display: flex;
  flex-direction: column;
  font-size: 12px;
  color: #666;
  gap: 4px;
}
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
