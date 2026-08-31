<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'

import AdminShell from '../components/layout/AdminShell.vue'
import BaseBadge from '../components/ui/BaseBadge.vue'
import BaseBanner from '../components/ui/BaseBanner.vue'
import BaseButton from '../components/ui/BaseButton.vue'
import BaseEmpty from '../components/ui/BaseEmpty.vue'
import BasePager from '../components/ui/BasePager.vue'
import BaseSkeleton from '../components/ui/BaseSkeleton.vue'
import { useAdminStatsStore } from '../stores/adminStats'

const router = useRouter()
const store = useAdminStatsStore()

// 会话状态仅做展示层本地化，未映射的状态原样显示
const SESSION_STATUS_LABELS: Record<string, string> = {
  active: '进行中',
  closed: '已结束',
  archived: '已归档',
}

function sessionStatusLabel(status: string): string {
  return SESSION_STATUS_LABELS[status] ?? status
}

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

function changePage(page: number): void {
  void store.loadSessions(page)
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
  <AdminShell active-key="sessions" title="会话列表" description="全部用户会话的总览与筛选">
    <section class="admin-filters">
      <div class="field">
        <label class="field-label" for="intent-filter">意图</label>
        <input
          id="intent-filter"
          v-model="store.sessionsIntent.value"
          class="field-input"
          type="text"
          placeholder="如 complaint"
          data-test="intent-filter"
        />
      </div>
      <div class="field">
        <label class="field-label" for="dislike-filter">含踩</label>
        <select
          id="dislike-filter"
          v-model="store.sessionsHasDislike.value"
          class="field-select"
          data-test="dislike-filter"
        >
          <option :value="undefined">全部</option>
          <option :value="true">仅含踩</option>
          <option :value="false">不含踩</option>
        </select>
      </div>
      <BaseButton type="button" variant="primary" size="sm" data-test="apply-filter" @click="applyFilter">
        筛选
      </BaseButton>
      <BaseButton type="button" variant="secondary" size="sm" data-test="reset-filter" @click="resetFilter">
        重置
      </BaseButton>
    </section>

    <BaseBanner v-if="store.sessionsError.value" variant="error" data-test="sessions-error">
      {{ store.sessionsError.value }}
    </BaseBanner>

    <div
      v-else-if="store.sessionsLoading.value && store.sessions.value.length === 0"
      class="admin-table-wrap admin-skeleton"
      aria-hidden="true"
    >
      <BaseSkeleton v-for="i in 6" :key="i" variant="text" style="height: 14px" />
    </div>

    <BaseEmpty
      v-else-if="store.sessions.value.length === 0"
      data-test="sessions-empty"
      title="暂无会话"
      description="用户发起会话后将在此显示"
    />

    <template v-else>
      <div class="admin-table-wrap">
        <table class="admin-table">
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
              class="is-clickable"
              data-test="session-row"
              @click="openDetail(s.id)"
            >
              <td>
                <button
                  type="button"
                  class="admin-table__row-link"
                  @click.stop="openDetail(s.id)"
                >
                  {{ s.title }}
                </button>
              </td>
              <td>{{ s.user.account ?? 'N/A' }}</td>
              <td>
                <BaseBadge :variant="s.status === 'active' ? 'success' : 'neutral'">{{ sessionStatusLabel(s.status) }}</BaseBadge>
              </td>
              <td class="num">{{ s.message_count }}</td>
              <td>
                <BaseBadge v-if="s.intent" variant="neutral">{{ s.intent }}</BaseBadge>
                <template v-else>-</template>
              </td>
              <td>
                <BaseBadge :variant="s.has_dislike ? 'danger' : 'neutral'">{{ s.has_dislike ? '是' : '否' }}</BaseBadge>
              </td>
              <td class="time">{{ formatTime(s.last_message_at) }}</td>
              <td class="time">{{ formatTime(s.created_at) }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <BasePager
        data-test="pager"
        :page="store.sessionsPage.value"
        :total-pages="store.sessionsMeta.value?.total_pages ?? 0"
        @change="changePage"
      />
    </template>
  </AdminShell>
</template>
