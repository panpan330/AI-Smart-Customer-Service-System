<script setup lang="ts">
import { ref } from 'vue'

import {
  PhArrowLeft,
  PhBooks,
  PhChartLineUp,
  PhChatsCircle,
  PhList,
  PhPulse,
  PhThumbsUp,
} from '@phosphor-icons/vue'

defineProps<{
  activeKey: string
  title?: string
  description?: string
  backTo?: string
}>()

// 导航态由视图通过 activeKey 传入，外壳不读取路由
const NAV_ITEMS = [
  { key: 'metrics', label: '指标概览', to: '/admin/metrics', icon: PhChartLineUp },
  { key: 'sessions', label: '会话列表', to: '/admin/sessions', icon: PhChatsCircle },
  { key: 'feedback', label: '反馈列表', to: '/admin/feedback', icon: PhThumbsUp },
  { key: 'knowledge-bases', label: '知识库管理', to: '/admin/knowledge-bases', icon: PhBooks },
  { key: 'status', label: '系统状态', to: '/status', icon: PhPulse },
] as const

const menuOpen = ref(false)
</script>

<template>
  <div class="admin-shell">
    <aside class="admin-shell__sidebar">
      <div class="admin-shell__brand">
        <span class="admin-shell__mark"><PhChatsCircle :size="18" /></span>
        <span class="admin-shell__brand-text">
          <span class="admin-shell__brand-name">AI 智能客服</span>
          <span class="admin-shell__brand-sub">管理控制台</span>
        </span>
      </div>
      <nav class="admin-shell__nav" aria-label="管理导航">
        <router-link
          v-for="item in NAV_ITEMS"
          :key="item.key"
          :to="item.to"
          class="admin-shell__nav-item"
          :class="{ 'admin-shell__nav-item--active': activeKey === item.key }"
          :aria-current="activeKey === item.key ? 'page' : undefined"
        >
          <component :is="item.icon" :size="20" />
          {{ item.label }}
        </router-link>
      </nav>
      <router-link to="/" class="admin-shell__nav-item admin-shell__back">
        <PhArrowLeft :size="20" />
        返回客服工作台
      </router-link>
    </aside>

    <div class="admin-shell__main">
      <header class="admin-shell__topbar">
        <span class="admin-shell__topbar-brand">AI 智能客服 · 管理控制台</span>
        <button
          type="button"
          class="admin-shell__menu-btn"
          :aria-expanded="menuOpen"
          aria-controls="admin-mobile-nav"
          aria-label="管理菜单"
          @click="menuOpen = !menuOpen"
        >
          <PhList :size="20" />
        </button>
      </header>

      <nav
        v-show="menuOpen"
        id="admin-mobile-nav"
        class="admin-shell__mobile-nav"
        aria-label="管理导航"
      >
        <router-link
          v-for="item in NAV_ITEMS"
          :key="item.key"
          :to="item.to"
          class="admin-shell__nav-item"
          :class="{ 'admin-shell__nav-item--active': activeKey === item.key }"
          :aria-current="activeKey === item.key ? 'page' : undefined"
          @click="menuOpen = false"
        >
          <component :is="item.icon" :size="20" />
          {{ item.label }}
        </router-link>
        <router-link to="/" class="admin-shell__nav-item" @click="menuOpen = false">
          <PhArrowLeft :size="20" />
          返回客服工作台
        </router-link>
      </nav>

      <div class="admin-shell__content">
        <router-link v-if="backTo" :to="backTo" class="admin-shell__back-link" data-test="back">
          <PhArrowLeft :size="14" />
          返回
        </router-link>
        <header class="admin-shell__page-header">
          <div class="admin-shell__page-heading">
            <h1 class="admin-shell__title"><slot name="title">{{ title }}</slot></h1>
            <p v-if="description" class="admin-shell__description">{{ description }}</p>
          </div>
          <div v-if="$slots.actions" class="admin-shell__page-actions">
            <slot name="actions" />
          </div>
        </header>
        <div class="admin-shell__page-body admin-stack">
          <slot />
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.admin-shell {
  flex: 1;
  display: grid;
  grid-template-columns: 228px minmax(0, 1fr);
  min-height: 100dvh;
}

/* 侧栏 */
.admin-shell__sidebar {
  position: sticky;
  top: 0;
  height: 100dvh;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  padding: 16px 0;
  background: var(--surface);
  border-right: 1px solid var(--border);
}

.admin-shell__brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 4px 16px 16px;
  margin-bottom: 8px;
  border-bottom: 1px solid var(--border);
}

.admin-shell__mark {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  border-radius: var(--radius-control);
  background: var(--accent);
  color: var(--on-accent);
}

.admin-shell__brand-text {
  display: flex;
  flex-direction: column;
  line-height: 1.3;
}

.admin-shell__brand-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-1);
}

.admin-shell__brand-sub {
  font-size: 12px;
  color: var(--text-3);
}

.admin-shell__nav {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 0 8px;
}

.admin-shell__nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  border-radius: var(--radius-control);
  font-size: 14px;
  color: var(--text-2);
  transition:
    background-color var(--dur-fast) var(--ease-out),
    color var(--dur-fast) var(--ease-out);
}

.admin-shell__nav-item:hover {
  background: var(--surface-2);
  color: var(--text-1);
  text-decoration: none;
}

.admin-shell__nav-item:focus-visible {
  box-shadow: var(--focus-ring);
  text-decoration: none;
}

/* 当前页：accent tint 背景 + 左侧强调边 */
.admin-shell__nav-item--active,
.admin-shell__nav-item--active:hover {
  background: var(--accent-tint);
  color: var(--accent-active);
  font-weight: 500;
  box-shadow: inset 3px 0 0 var(--accent);
}

.admin-shell__back {
  margin: auto 8px 4px;
}

/* 主区 */
.admin-shell__main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  width: 100%;
}

.admin-shell__topbar {
  display: none;
}

.admin-shell__mobile-nav {
  display: none;
}

.admin-shell__content {
  flex: 1;
  width: 100%;
  max-width: 100%;
  min-width: 0;
  padding: 24px 28px 48px;
}

.admin-shell__back-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-bottom: 8px;
  font-size: 13px;
  color: var(--text-3);
}

.admin-shell__back-link:hover {
  color: var(--accent);
  text-decoration: none;
}

.admin-shell__page-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px 16px;
  margin-bottom: 20px;
}

.admin-shell__title {
  font-size: 23px;
  font-weight: 600;
  letter-spacing: -0.01em;
  color: var(--text-1);
}

.admin-shell__description {
  margin-top: 4px;
  font-size: 13px;
  color: var(--text-3);
}

.admin-shell__page-actions {
  display: flex;
  align-items: center;
  flex-shrink: 0;
  gap: 8px;
}

.admin-shell__page-body {
  min-width: 0;
  width: 100%;
}

@media (max-width: 960px) {
  .admin-shell {
    display: flex;
    flex-direction: column;
    min-height: 100dvh;
  }

  .admin-shell__sidebar {
    display: none;
  }

  .admin-shell__topbar {
    position: sticky;
    top: 0;
    z-index: 20;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    min-width: 0;
    width: 100%;
    height: 56px;
    padding: 0 16px;
    background: var(--surface);
    border-bottom: 1px solid var(--border);
  }

  .admin-shell__topbar-brand {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: 14px;
    font-weight: 600;
    color: var(--text-1);
  }

  .admin-shell__menu-btn {
    display: grid;
    place-items: center;
    width: 40px;
    height: 40px;
    border: 1px solid var(--border-strong);
    border-radius: var(--radius-control);
    background: var(--surface);
    color: var(--text-1);
    cursor: pointer;
  }

  .admin-shell__menu-btn:focus-visible {
    box-shadow: var(--focus-ring);
  }

  .admin-shell__mobile-nav {
    display: flex;
    flex-direction: column;
    gap: 2px;
    width: 100%;
    padding: 8px;
    background: var(--surface);
    border-bottom: 1px solid var(--border);
    animation: admin-shell-menu 150ms var(--ease-out);
  }

  .admin-shell__mobile-nav .admin-shell__nav-item {
    min-width: 0;
  }

  .admin-shell__content {
    padding: 16px 16px 48px;
  }
}

@keyframes admin-shell-menu {
  from {
    opacity: 0;
    transform: translateY(-4px);
  }
}
</style>
