<script setup lang="ts">
import { PhCheckCircle, PhInfo, PhWarning, PhWarningCircle } from '@phosphor-icons/vue'

withDefaults(
  defineProps<{
    variant?: 'error' | 'warning' | 'success' | 'info'
  }>(),
  { variant: 'info' },
)
</script>

<template>
  <div class="ui-banner" :class="`ui-banner--${variant}`">
    <PhWarningCircle v-if="variant === 'error'" :size="16" class="ui-banner__icon" aria-hidden="true" />
    <PhWarning v-else-if="variant === 'warning'" :size="16" class="ui-banner__icon" aria-hidden="true" />
    <PhCheckCircle v-else-if="variant === 'success'" :size="16" class="ui-banner__icon" aria-hidden="true" />
    <PhInfo v-else :size="16" class="ui-banner__icon" aria-hidden="true" />
    <div class="ui-banner__body"><slot /></div>
  </div>
</template>

<style scoped>
.ui-banner {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 10px 12px;
  border: 1px solid;
  border-radius: var(--radius-control);
  font-size: 13px;
  line-height: 1.5;
}

.ui-banner__icon {
  flex-shrink: 0;
  margin-top: 2px;
}

.ui-banner__body {
  min-width: 0;
}

.ui-banner--error {
  background: var(--danger-bg);
  border-color: var(--danger-border);
  color: var(--danger);
}

.ui-banner--warning {
  background: var(--warning-bg);
  border-color: var(--warning-border);
  color: var(--warning);
}

.ui-banner--success {
  background: var(--success-bg);
  border-color: var(--success-border);
  color: var(--accent-active);
}

.ui-banner--info {
  background: var(--neutral-bg);
  border-color: var(--neutral-border);
  color: var(--text-2);
}
</style>
