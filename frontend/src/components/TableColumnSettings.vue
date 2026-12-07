<script setup lang="ts">
import { computed } from 'vue'
import { ArrowDown, ArrowUp, Setting } from '@element-plus/icons-vue'
import {
  TABLE_COLUMN_MAX_WIDTH,
  TABLE_COLUMN_MIN_WIDTH,
  type TableColumnSettingsController,
} from '../composables/useTableColumns'

const props = defineProps<{ settings: TableColumnSettingsController }>()
const columns = computed(() => props.settings.columns.value)
const visibleCount = computed(() => props.settings.visibleColumns.value.length)
</script>

<template>
  <el-popover placement="bottom-end" trigger="click" :width="340">
    <template #reference>
      <el-button :icon="Setting" :disabled="!columns.length">列设置</el-button>
    </template>

    <div class="column-settings__header">
      <strong>列设置</strong>
      <el-button link type="primary" @click="settings.reset()">恢复默认</el-button>
    </div>
    <p class="column-settings__hint">至少保留一个业务列；宽度留空时使用默认值。</p>
    <div class="column-settings__list">
      <div v-for="(column, index) in columns" :key="column.key" class="column-settings__row">
        <el-checkbox
          :model-value="column.visible"
          :disabled="column.visible && visibleCount === 1"
          :title="column.label"
          @change="settings.setVisible(column.key, $event === true)"
        >{{ column.label }}</el-checkbox>
        <el-input-number
          :model-value="column.width ?? null"
          :min="TABLE_COLUMN_MIN_WIDTH"
          :max="TABLE_COLUMN_MAX_WIDTH"
          :precision="0"
          :controls="false"
          :value-on-clear="null"
          :aria-label="`${column.label}列宽（像素）`"
          placeholder="默认"
          size="small"
          @change="settings.setWidth(column.key, $event)"
        />
        <el-button-group>
          <el-button
            :icon="ArrowUp"
            :disabled="index === 0"
            :aria-label="`上移${column.label}`"
            title="上移"
            size="small"
            @click="settings.moveColumn(column.key, 'up')"
          />
          <el-button
            :icon="ArrowDown"
            :disabled="index === columns.length - 1"
            :aria-label="`下移${column.label}`"
            title="下移"
            size="small"
            @click="settings.moveColumn(column.key, 'down')"
          />
        </el-button-group>
      </div>
    </div>
  </el-popover>
</template>

<style scoped>
.column-settings__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.column-settings__hint {
  margin: 6px 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.column-settings__list {
  max-height: 320px;
  overflow-y: auto;
}

.column-settings__row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 66px auto;
  align-items: center;
  gap: 8px;
  padding: 3px 2px;
}

.column-settings__row :deep(.el-checkbox__label) {
  overflow: hidden;
  text-overflow: ellipsis;
}

.column-settings__row :deep(.el-input-number) {
  width: 100%;
}
</style>
