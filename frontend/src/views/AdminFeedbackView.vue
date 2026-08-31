<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'

import { PhThumbsDown, PhThumbsUp } from '@phosphor-icons/vue'

import AdminShell from '../components/layout/AdminShell.vue'
import BaseBadge from '../components/ui/BaseBadge.vue'
import BaseBanner from '../components/ui/BaseBanner.vue'
import BaseEmpty from '../components/ui/BaseEmpty.vue'
import BasePager from '../components/ui/BasePager.vue'
import BaseSkeleton from '../components/ui/BaseSkeleton.vue'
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

function changePage(page: number): void {
  void store.loadFeedback(page)
}

onMounted(() => {
  void store.loadFeedback(1)
})

onUnmounted(() => {
  store.clear()
})
</script>

<template>
  <AdminShell active-key="feedback" title="反馈列表" description="用户对回答的评价与文字反馈">
    <section class="admin-filters">
      <div class="field">
        <label class="field-label" for="rating-filter">评分</label>
        <select
          id="rating-filter"
          v-model="store.feedbackRating.value"
          class="field-select"
          data-test="rating-filter"
          @change="applyFilter"
        >
          <option value="">全部</option>
          <option value="like">赞</option>
          <option value="dislike">踩</option>
        </select>
      </div>
    </section>

    <BaseBanner v-if="store.feedbackError.value" variant="error" data-test="feedback-error">
      {{ store.feedbackError.value }}
    </BaseBanner>

    <div
      v-else-if="store.feedbackLoading.value && store.feedbacks.value.length === 0"
      class="admin-table-wrap admin-skeleton"
      aria-hidden="true"
    >
      <BaseSkeleton v-for="i in 6" :key="i" variant="text" style="height: 14px" />
    </div>

    <BaseEmpty
      v-else-if="store.feedbacks.value.length === 0"
      data-test="feedback-empty"
      title="暂无反馈"
      description="用户点赞或点踩回答后将在此显示"
    />

    <template v-else>
      <div class="admin-table-wrap">
        <table class="admin-table">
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
              <td>
                <BaseBadge :variant="f.rating === 'like' ? 'success' : 'danger'">
                  <PhThumbsUp v-if="f.rating === 'like'" :size="14" />
                  <PhThumbsDown v-else :size="14" />
                  {{ f.rating === 'like' ? '赞' : '踩' }}
                </BaseBadge>
              </td>
              <td>{{ f.user.account ?? 'N/A' }}</td>
              <td class="admin-clamp" :title="f.question_summary ?? ''">{{ f.question_summary ?? '-' }}</td>
              <td class="admin-clamp" :title="f.answer_summary ?? ''">{{ f.answer_summary ?? '-' }}</td>
              <td class="num">{{ f.citation_count }}</td>
              <td class="admin-clamp" :title="f.comment ?? ''">{{ f.comment ?? '-' }}</td>
              <td class="time">{{ formatTime(f.created_at) }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <BasePager
        data-test="pager"
        :page="store.feedbackPage.value"
        :total-pages="store.feedbackMeta.value?.total_pages ?? 0"
        @change="changePage"
      />
    </template>
  </AdminShell>
</template>
