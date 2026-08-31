<script setup lang="ts">
withDefaults(
  defineProps<{
    variant?: 'success' | 'warning' | 'danger' | 'neutral' | 'accent' | 'outline'
    interactive?: boolean
  }>(),
  { variant: 'neutral', interactive: false },
)
</script>

<template>
  <component
    :is="interactive ? 'button' : 'span'"
    class="ui-badge"
    :class="`ui-badge--${variant}`"
    :type="interactive ? 'button' : undefined"
  >
    <slot />
  </component>
</template>

<style scoped>
.ui-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-height: 22px;
  padding: 1px 10px;
  border: 1px solid transparent;
  border-radius: var(--radius-pill);
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.5;
  white-space: nowrap;
}

button.ui-badge {
  cursor: pointer;
  transition:
    background-color var(--dur-fast) var(--ease-out),
    border-color var(--dur-fast) var(--ease-out);
}

button.ui-badge:focus-visible {
  box-shadow: var(--focus-ring);
}

button.ui-badge:active {
  transform: scale(0.98);
}

.ui-badge--success {
  background: var(--success-bg);
  border-color: var(--success-border);
  color: var(--accent-active);
}

.ui-badge--warning {
  background: var(--warning-bg);
  border-color: var(--warning-border);
  color: var(--warning);
}

.ui-badge--danger {
  background: var(--danger-bg);
  border-color: var(--danger-border);
  color: var(--danger);
}

.ui-badge--neutral {
  background: var(--neutral-bg);
  border-color: var(--neutral-border);
  color: var(--text-2);
}

.ui-badge--accent {
  background: var(--accent-tint);
  border-color: var(--accent-tint-border);
  color: var(--accent-active);
}

.ui-badge--outline {
  background: var(--surface);
  border-color: var(--accent);
  color: var(--accent);
}

button.ui-badge--outline:hover {
  background: var(--accent-tint);
}
</style>
