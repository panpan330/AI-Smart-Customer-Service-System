<script setup lang="ts">
import { computed, onMounted, onUnmounted } from 'vue'

import AdminShell from '../components/layout/AdminShell.vue'
import BaseBanner from '../components/ui/BaseBanner.vue'
import BaseEmpty from '../components/ui/BaseEmpty.vue'
import BaseSkeleton from '../components/ui/BaseSkeleton.vue'
import { useAdminStatsStore } from '../stores/adminStats'

const store = useAdminStatsStore()

function formatRate(value: number): string {
  return `${(value * 100).toFixed(2)}%`
}

const metrics = computed(() => {
  const overview = store.overview.value
  if (!overview) return []
  return [
    { key: 'accepted', label: '收录问题数', value: String(overview.accepted_questions), test: 'metric-accepted' },
    { key: 'completed', label: '完成回答', value: String(overview.completed_answers), test: 'metric-completed' },
    { key: 'fallback', label: '兜底回答', value: String(overview.fallback_answers), test: 'metric-fallback' },
    { key: 'failed', label: '失败回答', value: String(overview.failed_answers), test: 'metric-failed' },
    { key: 'fallback-rate', label: '兜底率', value: formatRate(overview.fallback_rate), test: 'metric-fallback-rate' },
    { key: 'positive', label: '赞', value: String(overview.positive_feedback), test: 'metric-positive' },
    { key: 'negative', label: '踩', value: String(overview.negative_feedback), test: 'metric-negative' },
    { key: 'latency', label: '平均首 Token 延迟(ms)', value: String(overview.average_first_token_latency_ms), test: 'metric-latency' },
  ]
})

const maxDaily = computed(() => {
  const peak = Math.max(
    0,
    ...store.dailyItems.value.map((d) => d.accepted_questions),
  )
  return peak === 0 ? 1 : peak
})

// 数据点 y 坐标：viewBox 0..100，数据区 5..95，与 Y 轴刻度位置一一对应
const chartPoints = computed(() => {
  const items = store.dailyItems.value
  if (items.length === 0) return []
  const w = 100
  const stepX = items.length > 1 ? w / (items.length - 1) : 0
  return items.map((d, i) => {
    const x = i * stepX
    const y = 95 - (d.accepted_questions / maxDaily.value) * 90
    return { x, y, date: d.date, value: d.accepted_questions }
  })
})

// 仅为非零值绘制小圆点，零值只走折线
const chartDots = computed(() => chartPoints.value.filter((p) => p.value > 0))

const polyline = computed(() =>
  chartPoints.value.map((p) => `${p.x},${p.y}`).join(' '),
)

// Y 轴刻度：0、1/3、2/3、峰值，与网格线位置一致
const yTicks = computed(() => {
  const max = maxDaily.value
  return [
    { value: max, top: '5%' },
    { value: Math.round((max / 3) * 2), top: '35%' },
    { value: Math.round(max / 3), top: '65%' },
    { value: 0, top: '95%' },
  ]
})

// 桌面 6 个均匀日期刻度；移动端只显示首、中、末 3 个（CSS 切换）
const xTicksFull = computed(() => {
  const items = store.dailyItems.value
  if (items.length === 0) return []
  const count = 6
  const indices = new Set<number>()
  for (let i = 0; i < count; i += 1) {
    indices.add(Math.round((i * (items.length - 1)) / (count - 1)))
  }
  return [...indices]
    .sort((a, b) => a - b)
    .map((i) => items[i].date.slice(0, 10))
})

const xTicksMini = computed(() => {
  const items = store.dailyItems.value
  if (items.length === 0) return []
  return [
    items[0].date.slice(0, 10),
    items[Math.floor((items.length - 1) / 2)].date.slice(0, 10),
    items[items.length - 1].date.slice(0, 10),
  ]
})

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
  <AdminShell active-key="metrics" title="指标概览" description="收录问题、回答质量与用户反馈的整体表现">
    <BaseBanner
      v-if="store.overviewError.value"
      variant="error"
      data-test="metrics-error"
    >
      {{ store.overviewError.value }}
    </BaseBanner>

    <div
      v-else-if="store.overviewLoading.value && !store.overview.value"
      class="metric-panel"
      aria-hidden="true"
    >
      <div v-for="i in 8" :key="i" class="metric-cell">
        <BaseSkeleton variant="text" style="width: 45%" />
        <BaseSkeleton variant="text" style="width: 60%; height: 20px" />
      </div>
    </div>

    <div v-else-if="store.overview.value" class="metric-panel">
      <div v-for="m in metrics" :key="m.key" class="metric-cell">
        <span class="metric-label">{{ m.label }}</span>
        <span class="metric-value" :data-test="m.test">{{ m.value }}</span>
      </div>
    </div>

    <section class="admin-panel chart-panel">
      <header class="admin-panel__header">
        <h2 class="admin-panel__title">日均问答量（{{ store.dailyTimezone.value }}）</h2>
      </header>
      <div class="admin-panel__body">
        <BaseBanner v-if="store.dailyError.value" variant="error" data-test="chart-error">
          {{ store.dailyError.value }}
        </BaseBanner>
        <BaseEmpty
          v-else-if="store.dailyItems.value.length === 0"
          data-test="chart-empty"
          title="暂无数据"
          description="暂无按日统计的问答数据"
        />
        <template v-else>
          <div class="chart-axis">
            <div class="chart-y" aria-hidden="true">
              <span
                v-for="t in yTicks"
                :key="t.top"
                class="chart-y__tick tabular-nums"
                :style="{ top: t.top }"
              >{{ t.value }}</span>
            </div>
            <div class="chart-plot">
              <svg
                class="daily-chart"
                viewBox="0 0 100 100"
                preserveAspectRatio="none"
                role="img"
                :aria-label="`近 ${store.dailyItems.value.length} 天日均问答量折线图，最高 ${maxDaily} 问`"
                data-test="daily-chart"
              >
                <line v-for="g in [5, 35, 65]" :key="g" class="chart-grid" x1="0" :y1="g" x2="100" :y2="g" />
                <line class="chart-baseline" x1="0" y1="95" x2="100" y2="95" />
                <polyline :points="polyline" class="chart-line" />
                <circle
                  v-for="p in chartDots"
                  :key="p.date"
                  :cx="p.x"
                  :cy="p.y"
                  r="1.3"
                  class="chart-dot"
                >
                  <title>{{ p.date }}：{{ p.value }} 个问题</title>
                </circle>
              </svg>
              <div class="chart-x chart-x--full tabular-nums" aria-hidden="true">
                <span v-for="d in xTicksFull" :key="d">{{ d }}</span>
              </div>
              <div class="chart-x chart-x--mini tabular-nums" aria-hidden="true">
                <span v-for="(d, i) in xTicksMini" :key="`${d}-${i}`">{{ d }}</span>
              </div>
            </div>
          </div>
          <!-- 完整逐日数值：视觉隐藏，屏幕阅读器可读 -->
          <ul class="chart-data-sr sr-only">
            <li v-for="d in store.dailyItems.value" :key="d.date">
              {{ formatTime(d.date) }}：{{ d.accepted_questions }} 个问题
            </li>
          </ul>
        </template>
      </div>
    </section>
  </AdminShell>
</template>

<style scoped>
/* 指标面板：单一容器 + 内部 1px 网格分隔 */
.metric-panel {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 1px;
  background: var(--border);
  border: 1px solid var(--border);
  border-radius: var(--radius-panel);
  overflow: hidden;
}

.metric-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 14px 16px;
  background: var(--surface);
  min-width: 0;
}

.metric-label {
  font-size: 12px;
  color: var(--text-3);
}

.metric-value {
  font-size: 22px;
  font-weight: 600;
  letter-spacing: -0.01em;
  color: var(--text-1);
  font-variant-numeric: tabular-nums;
}

.chart-panel {
  overflow: hidden;
}

/* Y 轴刻度（HTML，避免拉伸变形）与 SVG 绘图区对齐 */
.chart-axis {
  display: grid;
  grid-template-columns: 44px minmax(0, 1fr);
  column-gap: 8px;
}

.chart-y {
  position: relative;
  height: 240px;
}

.chart-y__tick {
  position: absolute;
  right: 0;
  transform: translateY(-50%);
  font-size: 11px;
  line-height: 1;
  color: var(--text-3);
}

.chart-plot {
  min-width: 0;
}

.daily-chart {
  display: block;
  width: 100%;
  max-width: 100%;
  height: 240px;
  overflow: visible;
}

.chart-grid {
  stroke: var(--border);
  stroke-width: 1;
  vector-effect: non-scaling-stroke;
}

.chart-baseline {
  stroke: var(--border-strong);
  stroke-width: 1;
  vector-effect: non-scaling-stroke;
}

.chart-line {
  fill: none;
  stroke: var(--accent);
  stroke-width: 2;
  vector-effect: non-scaling-stroke;
}

.chart-dot {
  fill: var(--accent);
}

.chart-x {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  margin-top: 6px;
  font-size: 11px;
  color: var(--text-3);
}

.chart-x--mini {
  display: none;
}

@media (max-width: 640px) {
  .chart-x--full {
    display: none;
  }

  .chart-x--mini {
    display: flex;
  }

  .chart-y {
    height: 180px;
  }

  .daily-chart {
    height: 180px;
  }
}

@media (max-width: 880px) {
  .metric-panel {
    grid-template-columns: repeat(2, 1fr);
  }
}
</style>
