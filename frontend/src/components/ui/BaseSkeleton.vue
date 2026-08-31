<script setup lang="ts">
withDefaults(
  defineProps<{
    variant?: 'text' | 'block' | 'circle'
  }>(),
  { variant: 'text' },
)
</script>

<template>
  <div class="ui-skeleton" :class="`ui-skeleton--${variant}`" aria-hidden="true"></div>
</template>

<style scoped>
.ui-skeleton {
  width: 100%;
  background: linear-gradient(90deg, var(--surface-3) 25%, #eef0f3 45%, var(--surface-3) 65%);
  background-size: 200% 100%;
  animation: ui-skeleton-shimmer 1.6s ease-in-out infinite;
}

.ui-skeleton--text {
  height: 12px;
  border-radius: 4px;
}

.ui-skeleton--block {
  height: 64px;
  border-radius: var(--radius-control);
}

.ui-skeleton--circle {
  width: 36px;
  height: 36px;
  border-radius: var(--radius-pill);
}

@keyframes ui-skeleton-shimmer {
  to {
    background-position: -200% 0;
  }
}
</style>
