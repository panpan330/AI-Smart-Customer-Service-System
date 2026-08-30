<script setup lang="ts">
import { computed, onMounted, onUnmounted } from 'vue'

import { useAdminStatsStore } from '../stores/adminStats'

const store = useAdminStatsStore()

function formatRate(value: number): string {
  return `${(value * 100).toFixed(2)}%`
}

const maxDaily = computed(() => {
  const peak = Math.max(
    0,
    ...store.dailyItems.value.map((d) => d.accepted_questions),
  )
  return peak === 0 ? 1 : peak
})

const chartPoints = computed(() => {
  const items = store.dailyItems.value
  if (items.length === 0) return []
  const w = 100
  const h = 100
  const stepX = items.length > 1 ? w / (items.length - 1) : 0
  return items.map((d, i) => {
    const x = i * stepX
    const y = h - (d.accepted_questions / maxDaily.value) * (h - 10) - 5
    return { x, y, date: d.date, value: d.accepted_questions }
  })
})

const polyline = computed(() =>
  chartPoints.value.map((p) => `${p.x},${p.y}`).join(' '),
)

function formatTime(iso: string): string {
  return iso.slice(0, 10)
}

onMounted(() => {
  void store.loadOverview()
  void store.loadDaily()
})

onUnmounted(() => {
  store.clear()
})
</script>

<template>
  <div class="admin-page" data-test="admin-metrics">
    <header class="page-header">
      <h1 data-test="admin-metrics-title">核心指标</h1>
    </header>

    <section class="metric-error" v-if="store.overviewError.value" data-test="metrics-error">
      {{ store.overviewError.value }}
    </section>

    <div v-else-if="store.overviewLoading.value && !store.overview.value" class="metric-loading">
      加载中…
    </div>

    <div v-else-if="store.overview.value" class="metric-grid">
      <div class="metric-card">
        <span class="metric-label">收录问题数</span>
        <span class="metric-value" data-test="metric-accepted">{{ store.overview.value.accepted_questions }}</span>
      </div>
      <div class="metric-card">
        <span class="metric-label">完成回答</span>
        <span class="metric-value" data-test="metric-completed">{{ store.overview.value.completed_answers }}</span>
      </div>
      <div class="metric-card">
        <span class="metric-label">兜底回答</span>
        <span class="metric-value" data-test="metric-fallback">{{ store.overview.value.fallback_answers }}</span>
      </div>
      <div class="metric-card">
        <span class="metric-label">失败回答</span>
        <span class="metric-value" data-test="metric-failed">{{ store.overview.value.failed_answers }}</span>
      </div>
      <div class="metric-card">
        <span class="metric-label">兜底率</span>
        <span class="metric-value" data-test="metric-fallback-rate">{{ formatRate(store.overview.value.fallback_rate) }}</span>
      </div>
      <div class="metric-card">
        <span class="metric-label">赞</span>
        <span class="metric-value" data-test="metric-positive">{{ store.overview.value.positive_feedback }}</span>
      </div>
      <div class="metric-card">
        <span class="metric-label">踩</span>
        <span class="metric-value" data-test="metric-negative">{{ store.overview.value.negative_feedback }}</span>
      </div>
      <div class="metric-card">
        <span class="metric-label">平均首 Token 延迟(ms)</span>
        <span class="metric-value" data-test="metric-latency">{{ store.overview.value.average_first_token_latency_ms }}</span>
      </div>
    </div>

    <section class="chart-section">
      <h2>日均问答量（{{ store.dailyTimezone.value }}）</h2>
      <div class="chart-error" v-if="store.dailyError.value" data-test="chart-error">
        {{ store.dailyError.value }}
      </div>
      <div v-else-if="store.dailyItems.value.length === 0" class="chart-empty" data-test="chart-empty">
        暂无数据
      </div>
      <template v-else>
        <svg class="daily-chart" viewBox="-5 -5 110 110" preserveAspectRatio="none" data-test="daily-chart">
          <polyline :points="polyline" class="chart-line" />
          <circle
            v-for="p in chartPoints"
            :key="p.date"
            :cx="p.x"
            :cy="p.y"
            r="1.6"
            class="chart-dot"
          >
            <title>{{ p.date }}：{{ p.value }} 个问题</title>
          </circle>
        </svg>
        <ul class="chart-legend">
          <li v-for="p in chartPoints" :key="p.date">
            {{ formatTime(p.date) }}：{{ p.value }}
          </li>
        </ul>
      </template>
    </section>
  </div>
</template>

<style scoped>
.admin-page {
  padding: 24px;
  max-width: 980px;
  margin: 0 auto;
}
.page-header h1 {
  margin: 0 0 16px;
  font-size: 22px;
}
.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
  margin-bottom: 24px;
}
.metric-card {
  background: #f5f7fa;
  border-radius: 8px;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.metric-label {
  font-size: 12px;
  color: #666;
}
.metric-value {
  font-size: 22px;
  font-weight: 600;
}
.chart-section h2 {
  font-size: 16px;
  margin: 0 0 10px;
}
.daily-chart {
  width: 100%;
  height: 220px;
  background: #fafbfc;
  border: 1px solid #e3e8ee;
  border-radius: 8px;
}
.chart-line {
  fill: none;
  stroke: #2563eb;
  stroke-width: 1.5;
}
.chart-dot {
  fill: #2563eb;
}
.chart-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
  padding: 0;
  list-style: none;
  margin-top: 12px;
  font-size: 12px;
  color: #555;
}
.metric-error,
.chart-error {
  color: #b91c1c;
  padding: 12px;
  background: #fef2f2;
  border-radius: 8px;
}
.metric-loading,
.chart-empty {
  color: #888;
  padding: 24px;
  text-align: center;
}
</style>
