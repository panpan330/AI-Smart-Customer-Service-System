<script setup lang="ts">
import { PhCaretLeft, PhCaretRight } from '@phosphor-icons/vue'

defineProps<{
  page: number
  totalPages: number
}>()

const emit = defineEmits<{
  change: [page: number]
}>()
</script>

<template>
  <nav v-if="totalPages > 1" class="ui-pager" aria-label="分页">
    <button
      type="button"
      class="ui-pager__btn"
      :disabled="page <= 1"
      @click="emit('change', page - 1)"
    >
      <PhCaretLeft :size="14" />
      上一页
    </button>
    <span class="ui-pager__status tabular-nums">第 {{ page }} / {{ totalPages }} 页</span>
    <button
      type="button"
      class="ui-pager__btn"
      :disabled="page >= totalPages"
      @click="emit('change', page + 1)"
    >
      下一页
      <PhCaretRight :size="14" />
    </button>
  </nav>
</template>

<style scoped>
.ui-pager {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
}

.ui-pager__btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-height: 32px;
  padding: 0 12px;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-control);
  background: var(--surface);
  color: var(--text-1);
  font: inherit;
  font-size: 13px;
  cursor: pointer;
  transition:
    background-color var(--dur-fast) var(--ease-out),
    border-color var(--dur-fast) var(--ease-out);
}

.ui-pager__btn:hover:not(:disabled) {
  background: var(--surface-2);
}

.ui-pager__btn:focus-visible {
  box-shadow: var(--focus-ring);
}

.ui-pager__btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.ui-pager__status {
  font-size: 13px;
  color: var(--text-3);
}
</style>
