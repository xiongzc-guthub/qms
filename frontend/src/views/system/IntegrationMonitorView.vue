<template>
  <div class="qms-page interfaces">
    <header class="page-head"><h1>接口监控</h1></header>
    <div class="qms-toolbar toolbar">
      <el-select v-model="direction" clearable placeholder="全部方向" aria-label="方向" @change="applyFilters">
        <el-option label="入站" value="INBOUND"/><el-option label="出站" value="OUTBOUND"/>
      </el-select>
      <el-select v-model="status" clearable placeholder="全部状态" aria-label="状态" @change="applyFilters">
        <el-option label="已接收" value="RECEIVED"/><el-option label="接收失败" value="FAILED"/>
      </el-select>
      <el-input v-model="keyword" clearable placeholder="接口名称、路径或目标系统" aria-label="搜索接口" @keyup.enter="applyFilters" @clear="applyFilters"/>
      <el-button type="primary" @click="applyFilters">查询</el-button>
      <el-button @click="resetFilters">重置</el-button>
      <span class="toolbar-spacer"/>
      <TableColumnSettings :settings="monitorColumns"/>
    </div>
    <el-alert v-if="error" type="error" :title="error" :closable="false" role="alert"/>
    <div class="qms-page__body">
      <el-table v-loading="loading" :data="rows" border stripe height="100%" class="qms-table" row-key="key">
        <el-table-column v-for="column in visibleColumns" :key="column.key" :prop="column.key" :label="column.label" :min-width="column.minWidth" show-overflow-tooltip>
          <template #default="{ row }">
            <el-tag v-if="column.key === 'enabled'" :type="row.enabled ? 'success' : 'info'">{{ row.enabled ? '已启用' : '未启用' }}</el-tag>
            <code v-else-if="column.key === 'path'">{{ row.path || '—' }}</code>
            <el-tag v-else-if="column.key === 'last_status'" :type="row.last_status === 'FAILED' ? 'danger' : row.last_status === 'SUCCESS' ? 'success' : 'info'">
              {{ row.last_status === 'FAILED' ? '失败' : row.last_status === 'SUCCESS' ? '成功' : '暂无记录' }}
            </el-tag>
            <span v-else-if="column.key === 'success_count'">{{ row.success_count }} / {{ row.failure_count }}</span>
            <span v-else-if="column.key === 'last_at'">{{ formatTime(row.last_at) }}</span>
            <span v-else-if="column.key === 'last_error'" :class="{ muted: !row.last_error }">{{ row.last_error || '—' }}</span>
            <template v-else>{{ row[column.key] ?? '—' }}</template>
          </template>
        </el-table-column>
        <el-table-column label="执行明细" width="100" fixed="right">
          <template #default="{ row }"><el-button type="primary" link @click="openExecutions(row)">执行明细</el-button></template>
        </el-table-column>
      </el-table>
    </div>
    <div class="qms-toolbar pagination" aria-label="接口分页">
      <el-pagination :current-page="page" :page-size="pageSize" :total="total" :page-sizes="[20,30,50]" layout="total, sizes, prev, pager, next"
        @current-change="changePage" @size-change="changeSize"/>
    </div>
    <el-dialog :model-value="!!active" append-to-body title="执行明细" width="min(1100px, 96vw)" @update:model-value="(value: boolean) => { if (!value) active = undefined }">
      <template v-if="active">
        <div class="exec-toolbar">
          <el-radio-group v-model="execStatus" size="small" @change="loadExecutions(1)">
            <el-radio-button value="">全部</el-radio-button>
            <el-radio-button value="SUCCESS">成功</el-radio-button>
            <el-radio-button value="FAILED">失败</el-radio-button>
          </el-radio-group>
          <span class="toolbar-spacer"/>
          <span class="muted">共 {{ execTotal }} 条执行记录</span>
        </div>
        <el-table v-loading="execLoading" :data="executions" border size="small" max-height="300" class="qms-table">
          <el-table-column label="结果" width="88"><template #default="{ row }">
            <el-tag :type="row.status === 'FAILED' ? 'danger' : 'success'" size="small">{{ row.status === 'FAILED' ? '失败' : '成功' }}</el-tag>
          </template></el-table-column>
          <el-table-column label="业务引用" min-width="150" show-overflow-tooltip><template #default="{ row }">{{ row.source_ref || '—' }}</template></el-table-column>
          <el-table-column label="时间" width="170"><template #default="{ row }">{{ formatTime(row.occurred_at) }}</template></el-table-column>
          <el-table-column label="失败原因" min-width="220" show-overflow-tooltip><template #default="{ row }">{{ row.error || '—' }}</template></el-table-column>
          <el-table-column label="传递字段" min-width="120"><template #default="{ row }">{{ Object.keys(row.fields || {}).length }} 个</template></el-table-column>
          <el-table-column label="操作" width="80" fixed="right"><template #default="{ row }">
            <el-button link type="primary" @click="showFields(row)">{{ row === detail ? '收起' : '查看' }}</el-button>
          </template></el-table-column>
        </el-table>
        <template v-if="detail">
          <h3 class="exec-detail__title">
            执行记录字段
            <span class="muted">{{ detail.status === 'FAILED' ? '失败 · ' + (detail.error || '未提供原因') : '成功' }} · {{ formatTime(detail.occurred_at) }}</span>
          </h3>
          <el-alert v-if="!detail.fields_recorded" type="info" :closable="false" show-icon class="exec-detail__notice"
            title="该记录写入时未保留字段快照，只能看到结果与原因。从此版本起的记录都会保留传递字段。"/>
          <el-table :data="Object.entries(detail.fields || {}).map(([name, value]) => ({ name, value }))" border size="small" max-height="260"
            :empty-text="detail.fields_recorded ? '本次请求没有可展示的业务字段' : '历史记录不保留字段'">
            <el-table-column prop="name" label="字段" min-width="160"/>
            <el-table-column label="值" min-width="360"><template #default="{ row }"><code>{{ row.value }}</code></template></el-table-column>
          </el-table>
        </template>
        <div class="qms-toolbar pagination">
          <el-pagination small :current-page="execPage" :page-size="20" :total="execTotal" layout="total, prev, pager, next" @current-change="loadExecutions"/>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import TableColumnSettings from '@/components/TableColumnSettings.vue'
import { useTableColumns } from '@/composables/useTableColumns'
import { useUserStore } from '@/stores/user'
import { isAxiosError } from 'axios'
import { listInterfaces, listInterfaceExecutions } from '@/api/integrationPlatform'
import type { InterfaceRow, InterfaceExecution } from '@/api/integrationPlatform'

const user = useUserStore()
const direction = ref(''), status = ref(''), keyword = ref('')
const applied = ref({ direction: '', status: '', search: '' })
const rows = ref<InterfaceRow[]>([]), loading = ref(false), error = ref('')
const page = ref(1), pageSize = ref(30), total = ref(0)
let sequence = 0
const monitorColumns = useTableColumns({
  accountKey: () => user.user?.id, pageKey: 'sys-integration-monitor',
  columns: [
    { key: 'group', label: '分类', minWidth: 105 }, { key: 'name', label: '接口名称', minWidth: 170 },
    { key: 'direction', label: '方向', minWidth: 80 }, { key: 'path', label: '接口路径', minWidth: 300 },
    { key: 'enabled', label: '启用', minWidth: 90 }, { key: 'success_count', label: '成功 / 失败', minWidth: 110 },
    { key: 'last_status', label: '最近结果', minWidth: 100 }, { key: 'last_error', label: '最近失败原因', minWidth: 240 },
    { key: 'last_at', label: '最近执行', minWidth: 170 },
  ],
})
const visibleColumns = monitorColumns.visibleColumns

function formatTime(value: string | null | undefined) {
  return value ? String(value).replace('T', ' ').replace(/(?:\.\d+)?(?:\+08:00)?$/, '') : '—'
}
function messageOf(e: unknown, fallback: string) {
  if (!isAxiosError(e)) return fallback
  const body = e.response?.data as { detail?: unknown; msg?: unknown } | undefined
  const text = body?.detail ?? body?.msg
  return typeof text === 'string' && text.trim() ? text : fallback
}
async function load() {
  const id = ++sequence
  loading.value = true; error.value = ''
  try {
    const filter = Object.fromEntries(Object.entries(applied.value).filter(([, value]) => value))
    const result = await listInterfaces({ page: page.value, pageSize: pageSize.value, ...filter })
    if (id !== sequence) return
    rows.value = result.data.records
    total.value = result.data.total
  } catch (e) { if (id === sequence) error.value = messageOf(e, '接口监控数据加载失败。') }
  finally { if (id === sequence) loading.value = false }
}
function applyFilters() { page.value = 1; applied.value = { direction: direction.value, status: status.value, search: keyword.value.trim() }; void load() }
function resetFilters() { direction.value = ''; status.value = ''; keyword.value = ''; applyFilters() }
function changePage(value: number) { page.value = value; void load() }
function changeSize(value: number) { pageSize.value = value; page.value = 1; void load() }
watch(() => user.user?.id, () => void load(), { immediate: true })

const active = ref<InterfaceRow>()
const executions = ref<InterfaceExecution[]>([]), execLoading = ref(false), execPage = ref(1), execTotal = ref(0)
const execStatus = ref('')
const detail = ref<InterfaceExecution>()
async function openExecutions(row: InterfaceRow) {
  active.value = row; detail.value = undefined; execStatus.value = ''; executions.value = []; execPage.value = 1; execTotal.value = 0
  await loadExecutions(1)
}
function showFields(row: InterfaceExecution) { detail.value = detail.value === row ? undefined : row }
async function loadExecutions(pageNumber: number) {
  if (!active.value) return
  execPage.value = pageNumber; execLoading.value = true
  try {
    const result = await listInterfaceExecutions(active.value.key, { page: pageNumber, pageSize: 20, ...(execStatus.value ? { status: execStatus.value } : {}) })
    executions.value = result.data.records
    execTotal.value = result.data.total
    detail.value = result.data.records.length === 1 ? result.data.records[0] : undefined
  } catch (e) { error.value = messageOf(e, '执行明细加载失败。'); executions.value = [] }
  finally { execLoading.value = false }
}
</script>

<style scoped>
/* Hallmark · shape: app screen · genre: QMS integration monitoring · theme: inherited tokens */
.interfaces { min-width: 0; }
.page-head { padding: 12px 16px 0; }
h1 { margin: 0; min-width: 0; overflow-wrap: break-word; font-size: var(--el-font-size-large); }
.toolbar { gap: 8px; padding: 8px 16px; min-height: 48px; height: auto; flex-wrap: wrap; }
.toolbar .el-input { width: 260px; }
.toolbar .el-select { width: 150px; }
.toolbar-spacer { margin-inline-start: auto; }
.pagination { justify-content: flex-end; padding: 8px 4px; }
.muted { color: var(--el-text-color-secondary); font-size: 12px; }
.exec-toolbar { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }
.exec-detail__title { display: flex; align-items: baseline; gap: 10px; }
.exec-detail__notice { margin-bottom: 8px; }
.summary { display: grid; grid-template-columns: 90px minmax(0, 1fr); gap: 8px; }
.summary dt { color: var(--el-text-color-secondary); }
.summary dd { margin: 0; overflow-wrap: anywhere; }
code { white-space: pre-wrap; overflow-wrap: anywhere; }
</style>