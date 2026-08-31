<script setup lang="ts">
withDefaults(
  defineProps<{
    variant?: 'primary' | 'secondary' | 'ghost' | 'danger'
    size?: 'md' | 'sm' | 'lg'
    block?: boolean
    loading?: boolean
    disabled?: boolean
  }>(),
  { variant: 'secondary', size: 'md', block: false, loading: false, disabled: false },
)
</script>

<template>
  <button
    class="ui-btn"
    :class="[`ui-btn--${variant}`, `ui-btn--${size}`, { 'ui-btn--block': block }]"
    :disabled="disabled || loading"
    :aria-busy="loading || undefined"
  >
    <span v-if="loading" class="ui-btn__spinner" aria-hidden="true"></span>
    <slot />
  </button>
</template>

<style scoped>
.ui-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 36px;
  padding: 0 16px;
  border: 1px solid transparent;
  border-radius: var(--radius-control);
  font: inherit;
  font-size: 14px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  transition:
    background-color var(--dur-fast) var(--ease-out),
    border-color var(--dur-fast) var(--ease-out),
    color var(--dur-fast) var(--ease-out);
}

.ui-btn:active:not(:disabled) {
  transform: scale(0.98);
}

.ui-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.ui-btn:focus-visible {
  box-shadow: var(--focus-ring);
}

.ui-btn--block {
  display: flex;
  width: 100%;
}

.ui-btn--sm {
  min-height: 30px;
  padding: 0 12px;
  font-size: 13px;
}

/* 主操作大按钮：与 44px 单行输入同高 */
.ui-btn--lg {
  min-height: 44px;
  padding: 0 20px;
}

.ui-btn--primary {
  background: var(--accent);
  color: var(--on-accent);
}

.ui-btn--primary:hover:not(:disabled) {
  background: var(--accent-hover);
}

.ui-btn--primary:active:not(:disabled) {
  background: var(--accent-active);
}

.ui-btn--secondary {
  background: var(--surface);
  border-color: var(--border-strong);
  color: var(--text-1);
}

.ui-btn--secondary:hover:not(:disabled) {
  background: var(--surface-2);
  border-color: #b7c0c9;
}

.ui-btn--ghost {
  background: transparent;
  color: var(--accent);
}

.ui-btn--ghost:hover:not(:disabled) {
  background: var(--accent-tint);
}

.ui-btn--danger {
  background: var(--danger);
  color: var(--on-accent);
}

.ui-btn--danger:hover:not(:disabled) {
  background: #9a1f18;
}

.ui-btn__spinner {
  width: 14px;
  height: 14px;
  flex-shrink: 0;
  border: 2px solid currentColor;
  border-top-color: transparent;
  border-radius: var(--radius-pill);
  animation: ui-btn-spin 0.7s linear infinite;
}

@keyframes ui-btn-spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
