<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'

import {
  PhDatabase,
  PhHardDrives,
  PhRobot,
  PhSparkle,
  PhStack,
} from '@phosphor-icons/vue'

import { API_BASE_URL, fetchLive, fetchReady } from '../api/health'
import type { LiveHealth, ReadyHealth } from '../types'
import BaseBadge from '../components/ui/BaseBadge.vue'
import BaseBanner from '../components/ui/BaseBanner.vue'
import BaseButton from '../components/ui/BaseButton.vue'

const APP_NAME = 'AI 智能客服'
const APP_DESCRIPTION = '环境连接检查：验证后端服务、MySQL、Qdrant 以及 AI 配置状态。'

type RawState =
  | 'loading'
  | 'up'
  | 'down'
  | 'configured'
  | 'not_configured'
  | 'error'

const STATUS_ICONS = {
  backend: PhHardDrives,
  mysql: PhDatabase,
  qdrant: PhStack,
  llm: PhRobot,
  embedding: PhSparkle,
} as const

const loading = ref(true)
const backendError = ref(false)
const live = ref<LiveHealth | null>(null)
const ready = ref<ReadyHealth | null>(null)
let controller: AbortController | null = null

function stateOf(value: string | undefined): RawState {
  if (value === undefined || value === null) {
    return 'error'
  }
  if (value === 'up' || value === 'configured') {
    return 'up'
  }
  return 'down'
}

function configuredStateOf(value: string | undefined): RawState {
  if (value === undefined || value === null) {
    return 'error'
  }
  return value === 'configured' ? 'configured' : 'not_configured'
}

const backendState = computed<RawState>(() => {
  if (loading.value && !backendError.value) {
    return 'loading'
  }
  if (backendError.value) {
    return 'error'
  }
  return live.value?.status === 'ok' ? 'up' : 'down'
})

const items = computed(() => [
  { key: 'backend', label: '后端服务', labelEn: 'Backend', state: backendState.value, icon: STATUS_ICONS.backend },
  { key: 'mysql', label: 'MySQL', labelEn: '', state: stateOf(ready.value?.dependencies.mysql), icon: STATUS_ICONS.mysql },
  { key: 'qdrant', label: 'Qdrant', labelEn: '', state: stateOf(ready.value?.dependencies.qdrant), icon: STATUS_ICONS.qdrant },
  {
    key: 'llm',
    label: '通义千问配置',
    labelEn: 'Qwen Config',
    state: configuredStateOf(ready.value?.dependencies.llm_config),
    icon: STATUS_ICONS.llm,
  },
  {
    key: 'embedding',
    label: '向量模型配置',
    labelEn: 'Embedding Config',
    state: configuredStateOf(ready.value?.dependencies.embedding_config),
    icon: STATUS_ICONS.embedding,
  },
])

const version = computed(() => live.value?.version ?? '未知')

function textFor(state: RawState): string {
  switch (state) {
    case 'loading':
      return '检查中…'
    case 'up':
      return '正常'
    case 'down':
      return '异常'
    case 'configured':
      return '已配置'
    case 'not_configured':
      return '未配置'
    case 'error':
      return '后端无法访问'
  }
}

type BadgeVariant = 'success' | 'warning' | 'danger' | 'neutral'

function badgeVariantFor(state: RawState): BadgeVariant {
  switch (state) {
    case 'loading':
      return 'neutral'
    case 'up':
    case 'configured':
      return 'success'
    case 'not_configured':
      return 'warning'
    case 'down':
    case 'error':
      return 'danger'
  }
}

async function refresh(): Promise<void> {
  controller?.abort()
  controller = new AbortController()
  const signal = controller.signal
  loading.value = true
  backendError.value = false
  try {
    const [liveResult, readyResult] = await Promise.all([
      fetchLive(fetch, signal),
      fetchReady(fetch, signal),
    ])
    if (signal.aborted) {
      return
    }
    live.value = liveResult
    ready.value = readyResult
  } catch {
    if (signal.aborted) {
      return
    }
    backendError.value = true
    live.value = null
    ready.value = null
  } finally {
    if (!signal.aborted) {
      loading.value = false
    }
  }
}

onMounted(refresh)
onUnmounted(() => controller?.abort())
</script>

<template>
  <main class="status-page">
    <header class="status-header">
      <h1 class="status-title">{{ APP_NAME }}</h1>
      <p class="status-meta">版本 {{ version }} · 后端地址 {{ API_BASE_URL }}</p>
      <p class="status-desc">{{ APP_DESCRIPTION }}</p>
      <div class="status-actions">
        <BaseButton
          class="recheck"
          variant="primary"
          size="sm"
          data-test="recheck"
          @click="refresh"
        >
          {{ loading ? '检查中…' : '重新检查' }}
        </BaseButton>
        <router-link class="status-home-link" to="/">返回首页</router-link>
      </div>
    </header>

    <BaseBanner v-if="backendError" variant="error" role="alert" class="error-banner">
      后端无法访问：请确认后端服务已启动（{{ API_BASE_URL }}），再点击“重新检查”。
    </BaseBanner>

    <section class="status-list" aria-label="环境连接状态">
      <article v-for="item in items" :key="item.key" class="status-row">
        <span class="status-row__icon" aria-hidden="true">
          <component :is="item.icon" :size="18" />
        </span>
        <div class="status-row__name">
          <h2 class="status-row__label">{{ item.label }}</h2>
          <span v-if="item.labelEn" class="status-row__label-en">{{ item.labelEn }}</span>
        </div>
        <BaseBadge :variant="badgeVariantFor(item.state)">{{ textFor(item.state) }}</BaseBadge>
      </article>
    </section>
  </main>
</template>

<style scoped>
.status-page {
  flex: 1;
  width: 100%;
  max-width: 700px;
  margin: 0 auto;
  padding: 56px 24px 72px;
}

.status-title {
  font-size: 25px;
  font-weight: 600;
  letter-spacing: -0.01em;
  color: var(--text-1);
}

.status-meta {
  margin-top: 8px;
  font-size: 13px;
  color: var(--text-3);
  word-break: break-all;
}

.status-desc {
  margin-top: 16px;
  font-size: 14px;
  color: var(--text-2);
}

.status-actions {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-top: 24px;
}

.status-home-link {
  font-size: 13px;
  color: var(--text-2);
}

.status-home-link:hover {
  color: var(--accent);
  text-decoration: none;
}

.error-banner {
  margin-top: 28px;
}

/* 依赖状态列表：1px 容器 + 行分隔，不做卡片阵列 */
.status-list {
  margin-top: 32px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-panel);
  overflow: hidden;
}

.status-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 20px;
}

.status-row + .status-row {
  border-top: 1px solid var(--border);
}

.status-row__icon {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  border-radius: var(--radius-control);
  background: var(--surface-2);
  color: var(--text-2);
}

.status-row__name {
  flex: 1;
  min-width: 0;
}

.status-row__label {
  font-size: 14px;
  font-weight: 500;
  color: var(--text-1);
}

.status-row__label-en {
  display: block;
  margin-top: 1px;
  font-size: 12px;
  font-weight: 400;
  color: var(--text-3);
}

@media (max-width: 560px) {
  .status-page {
    padding: 32px 16px 48px;
  }

  .status-row {
    padding: 12px 16px;
  }
}
</style>
