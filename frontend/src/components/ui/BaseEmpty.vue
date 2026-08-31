<script setup lang="ts">
defineProps<{
  title: string
  description?: string
}>()
</script>

<template>
  <div class="ui-empty">
    <div v-if="$slots.icon" class="ui-empty__icon" aria-hidden="true">
      <slot name="icon" />
    </div>
    <p class="ui-empty__title">{{ title }}</p>
    <p v-if="description || $slots.default" class="ui-empty__description">
      <slot>{{ description }}</slot>
    </p>
    <div v-if="$slots.action" class="ui-empty__action">
      <slot name="action" />
    </div>
  </div>
</template>

<style scoped>
.ui-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 40px 16px;
  text-align: center;
}

.ui-empty__icon {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  margin-bottom: 4px;
  border-radius: var(--radius-pill);
  background: var(--surface-2);
  color: var(--text-3);
}

.ui-empty__title {
  font-size: 14px;
  font-weight: 500;
  color: var(--text-1);
}

.ui-empty__description {
  max-width: 360px;
  font-size: 13px;
  color: var(--text-3);
}

.ui-empty__action {
  margin-top: 8px;
}
</style>
