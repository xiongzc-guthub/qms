<script setup lang="ts">
import { computed, ref, toValue } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Setting } from '@element-plus/icons-vue'
import type { TableColumnSettingsController } from '../composables/useTableColumns'

interface DraftRow {
  key: string
  label: string
  visible: boolean
}

const props = defineProps<{ settings: TableColumnSettingsController }>()
const dialog = ref(false)
const draft = ref<DraftRow[]>([])
const error = ref('')
const resetting = ref(false)

const saving = computed(() => toValue(props.settings.saving))
const visibleRows = computed(() => draft.value.filter((row) => row.visible))
const canSave = computed(() => visibleRows.value.length > 0 && !saving.value)

function open() {
  // 只暴露三项：原名称（列标识）、显示名称（表头文字）、是否显示。
  draft.value = (toValue(props.settings.columns) ?? []).map((row) => ({ key: row.key, label: row.label, visible: row.visible }))
  error.value = ''
  dialog.value = true
}

function toggle(key: string, checked: boolean) {
  const row = draft.value.find((item) => item.key === key)
  if (row) row.visible = checked
}

function rename(key: string, label: string) {
  const row = draft.value.find((item) => item.key === key)
  if (row) row.label = label
}

async function save() {
  if (!canSave.value) return
  error.value = ''
  try {
    await props.settings.apply(draft.value.map((row) => ({ ...row, label: row.label.trim() || row.key })))
    dialog.value = false
    ElMessage.success('已保存到当前账号')
  } catch {
    error.value = toValue(props.settings.failed) || '保存失败，请稍后重试。'
  }
}

async function reset() {
  try {
    await ElMessageBox.confirm('恢复后该页面按默认列显示，账号配置会被清除。', '恢复默认列', { type: 'warning' })
  } catch {
    return
  }
  resetting.value = true
  try {
    await props.settings.reset()
    draft.value = (toValue(props.settings.columns) ?? []).map((row) => ({ key: row.key, label: row.label, visible: row.visible }))
    ElMessage.success('已恢复默认列')
  } catch {
    error.value = toValue(props.settings.failed) || '恢复失败，请稍后重试。'
  } finally {
    resetting.value = false
  }
}
</script>

<template>
  <el-button :icon="Setting" @click="open">列设置</el-button>

  <el-dialog
    v-model="dialog"
    title="公共配置"
    width="min(1000px, 96vw)"
    append-to-body
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
  >
    <p class="column-config__hint">保存后按当前登录账号生效，换电脑或浏览器登录一致；未登录时只在本机临时生效。</p>
    <div class="column-config">
      <div class="column-config__table" role="region" aria-label="字段配置">
        <el-table :data="draft" row-key="key" border size="small" max-height="460" empty-text="没有可配置的列">
          <el-table-column label="原名称" min-width="150" header-align="center">
            <template #default="{ row }"><span class="column-config__key">{{ row.key }}</span></template>
          </el-table-column>
          <el-table-column label="显示名称" min-width="190" header-align="center">
            <template #default="{ row }">
              <el-input v-model="row.label" size="small" maxlength="24" :aria-label="`${row.key} 的显示名称`" @input="rename(row.key, $event)" />
            </template>
          </el-table-column>
          <el-table-column label="是否显示" width="90" align="center" header-align="center">
            <template #default="{ row }">
              <el-checkbox :model-value="row.visible" :aria-label="`显示${row.label || row.key}`" @change="toggle(row.key, $event === true)" />
            </template>
          </el-table-column>
        </el-table>
      </div>
      <div class="column-config__selected" role="region" aria-label="当前选择显示的字段">
        <div class="column-config__selected-title">当前选择显示的字段</div>
        <div class="column-config__selected-body">
          <span v-for="row in visibleRows" :key="row.key" class="column-config__badge">
            {{ row.label || row.key }}
            <button type="button" :aria-label="`隐藏${row.label || row.key}`" @click="toggle(row.key, false)">×</button>
          </span>
          <span v-if="!visibleRows.length" class="column-config__empty">至少保留一个字段</span>
        </div>
        <div class="column-config__selected-count">共 {{ visibleRows.length }} / {{ draft.length }} 个字段</div>
      </div>
    </div>
    <el-alert v-if="error" type="error" :title="error" :closable="false" role="alert" />
    <template #footer>
      <el-button link type="danger" :loading="resetting" :disabled="saving" @click="reset">恢复默认列</el-button>
      <el-button :disabled="saving" @click="dialog = false">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="!canSave" @click="save">保存</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.column-config {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(220px, 280px);
  gap: 12px;
  align-items: start;
}

.column-config__hint {
  margin: 0 0 10px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.column-config__table {
  min-width: 0;
}

.column-config__key {
  color: var(--el-text-color-regular);
  font-size: 12px;
}

.column-config__selected {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--el-border-color-light);
  border-radius: 4px;
  min-height: 220px;
  max-height: 470px;
}

.column-config__selected-title {
  padding: 8px 10px;
  border-bottom: 1px solid var(--el-border-color-lighter);
  color: var(--el-text-color-regular);
  font-weight: 600;
}

.column-config__selected-body {
  flex: 1;
  padding: 8px 10px;
  overflow-y: auto;
}

.column-config__selected-count {
  padding: 6px 10px;
  border-top: 1px solid var(--el-border-color-lighter);
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.column-config__badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin: 0 6px 6px 0;
  padding: 2px 6px 2px 8px;
  border: 1px solid var(--el-border-color);
  border-radius: 3px;
  background: var(--el-fill-color-lighter);
  font-size: 12px;
}

.column-config__badge button {
  border: 0;
  background: none;
  cursor: pointer;
  color: var(--el-text-color-secondary);
  padding: 0 2px;
  font-size: 13px;
  line-height: 1;
}

.column-config__empty {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

@media (max-width: 760px) {
  .column-config {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>