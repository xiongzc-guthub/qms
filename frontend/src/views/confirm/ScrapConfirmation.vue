<template>
  <div class="qms-page scrap-workspace">
    <el-tabs :model-value="status" class="scrap-tabs" aria-label="报废确认状态" @update:model-value="changeStatus">
      <el-tab-pane v-for="tab in tabs" :key="tab.value" :label="tab.label" :name="tab.value" lazy>
        <div v-if="tab.value === status" class="qms-page">
          <form class="qms-toolbar scrap-toolbar" @submit.prevent="scan">
            <el-input v-model="scanInput" class="scrap-scanner" aria-label="扫描或输入任务卡号"
              placeholder="扫描或输入任务卡号" autocomplete="off" maxlength="120" clearable @clear="clearScan" />
            <el-button :icon="Search" type="primary" native-type="submit">查询</el-button>
            <el-tag type="info" effect="plain" class="scrap-mode">MES 模拟模式</el-tag>
          </form>

          <div id="scrap-results" class="qms-page__body" :aria-label="statusLabels[status]" :aria-busy="loading">
            <div class="qms-toolbar">
              <div class="qms-toolbar__right"><TableColumnSettings :settings="columnSettings" /></div>
            </div>
            <el-table v-loading="loading" :data="rows" row-key="id" class="qms-table"
              border stripe height="100%" :aria-label="`${statusLabels[status]}报废记录`">
              <el-table-column v-for="column in visibleColumns" :key="column.key" :prop="column.key" :label="column.label" :min-width="column.minWidth" show-overflow-tooltip>
                <template #default="{ row }">
                  <el-tag v-if="column.key === 'decision'" size="small" :type="row.decision === 'CONFIRMED' ? 'success' : 'info'">{{ decisionLabel(row.decision) }}</el-tag>
                  <template v-else-if="column.key === 'receipt'">{{ row.simulation_receipt ? '已模拟回传' : '—' }}</template>
                  <template v-else>{{ scrapCell(row, column.key) }}</template>
                </template>
              </el-table-column>
              <el-table-column label="操作" :width="status === 'COMPLETED' ? 88 : 144" fixed="right">
                <template #default="{ row }: { row: ScrapConfirmationRow }">
                  <div class="scrap-actions">
                    <el-button v-if="row.status === 'COMPLETED'" link type="primary" @click="openRecord(row, 'view')">详情</el-button>
                    <template v-else>
                      <el-button link type="primary" @click="openRecord(row, 'confirm')">{{ row.status === 'REVIEW' ? '复判确认' : '确认' }}</el-button>
                      <el-button v-if="row.status === 'PENDING'" link type="primary" @click="openRecord(row, 'transfer')">转复判</el-button>
                      <el-button v-else link type="danger" @click="openRecord(row, 'reject')">驳回</el-button>
                    </template>
                  </div>
                </template>
              </el-table-column>
              <template #empty>
                <div v-if="loadError" role="alert">
                  {{ loadError }} <el-button link type="primary" @click="loadRows">重试</el-button>
                </div>
                <span v-else-if="!loading" role="status">{{ scannedCard ? `未找到任务卡号「${scannedCard}」的${statusLabels[status]}记录` : `暂无${statusLabels[status]}记录` }}</span>
              </template>
            </el-table>
          </div>

          <div class="qms-pager scrap-pager">
            <el-pagination :current-page="page" :page-size="pageSize" :total="total" :page-sizes="pageSizes"
              :disabled="loading || !!loadError" layout="total, sizes, prev, pager, next, jumper"
              @update:current-page="changePage" @update:page-size="changePageSize" />
          </div>
        </div>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="dialogVisible" class="scrap-dialog" :title="dialogTitle"
      width="min(760px, calc(100% - 24px))" destroy-on-close :close-on-click-modal="false"
      :close-on-press-escape="!submitting" :show-close="!submitting" @close="clearDialog">
      <div v-if="detailLoading" role="status">正在加载报废记录…</div>
      <el-alert v-else-if="detailError" :title="detailError" type="error" :closable="false" show-icon>
        <el-button link type="primary" @click="loadDetail">重试</el-button>
      </el-alert>
      <template v-else-if="detail">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="报废单号">{{ detail.scrap_no }}</el-descriptions-item>
          <el-descriptions-item label="任务卡号">{{ detail.task_card_no }}</el-descriptions-item>
          <el-descriptions-item label="产品名称">{{ detail.product_name || '—' }}</el-descriptions-item>
          <el-descriptions-item label="产品编码">{{ detail.product_code || '—' }}</el-descriptions-item>
          <el-descriptions-item label="图号">{{ detail.drawing_no || '—' }}</el-descriptions-item>
          <el-descriptions-item label="申报数量">{{ quantityLabel(detail.declared_quantity, detail.unit) }}</el-descriptions-item>
          <el-descriptions-item label="申请人">{{ detail.applicant || '—' }}</el-descriptions-item>
          <el-descriptions-item label="申请时间">{{ dateLabel(detail.declared_at) }}</el-descriptions-item>
          <el-descriptions-item label="申报原因" :span="2">{{ detail.declared_reason || '—' }}</el-descriptions-item>
          <template v-if="detail.status === 'COMPLETED'">
            <el-descriptions-item label="判定结果">{{ decisionLabel(detail.decision) }}</el-descriptions-item>
            <el-descriptions-item label="确认数量">{{ quantityLabel(detail.confirmed_quantity, detail.unit) }}</el-descriptions-item>
            <el-descriptions-item label="完成时间">{{ dateLabel(detail.completed_at) }}</el-descriptions-item>
            <el-descriptions-item label="回传状态">{{ detail.simulation_receipt ? '已模拟回传' : '未记录模拟回传' }}</el-descriptions-item>
            <el-descriptions-item label="判定原因" :span="2">{{ detail.decision_reason || '—' }}</el-descriptions-item>
            <template v-if="detail.simulation_receipt">
              <el-descriptions-item label="模拟回传编号">{{ detail.simulation_receipt.receipt_no }}</el-descriptions-item>
              <el-descriptions-item label="模拟回传时间">{{ dateLabel(detail.simulation_receipt.recorded_at) }}</el-descriptions-item>
            </template>
          </template>
        </el-descriptions>

        <template v-if="detail.audit_history.length">
          <el-divider content-position="left">处理记录</el-divider>
          <el-table :data="detail.audit_history" class="qms-table" border size="small" max-height="210" aria-label="报废处理记录">
            <el-table-column label="动作" min-width="102">
              <template #default="{ row }">{{ auditLabel(row.action, row.from_status) }}</template>
            </el-table-column>
            <el-table-column prop="operator" label="处理人" min-width="96" show-overflow-tooltip />
            <el-table-column prop="reason" label="原因" min-width="145" show-overflow-tooltip />
            <el-table-column label="处理时间" width="164">
              <template #default="{ row }">{{ dateLabel(row.created_at) }}</template>
            </el-table-column>
          </el-table>
        </template>

        <el-form v-if="canSubmit" class="scrap-form" label-position="top" :disabled="submitting" @submit.prevent="submit">
          <el-form-item v-if="dialogAction === 'confirm'" label="确认数量" required>
            <el-input v-model="quantity" inputmode="decimal" maxlength="20" />
          </el-form-item>
          <el-form-item :label="reasonLabel" required>
            <el-input v-model="reason" type="textarea" :rows="3" maxlength="500" show-word-limit />
          </el-form-item>
        </el-form>
        <el-alert v-if="submissionError" class="scrap-error" :title="submissionError" type="error" :closable="false" show-icon />
      </template>
      <template #footer>
        <el-button :disabled="submitting" @click="dialogVisible = false">{{ canSubmit ? '取消' : '关闭' }}</el-button>
        <el-button v-if="canSubmit" :type="dialogAction === 'reject' ? 'danger' : 'primary'"
          :loading="submitting" @click="submit">{{ dialogTitle }}</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter, type LocationQueryRaw } from 'vue-router'
import { Search } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { isAxiosError } from 'axios'
import {
  getScrapConfirmation, listScrapConfirmations, scrapError, submitScrapAction,
  type ScrapAction, type ScrapCommand, type ScrapConfirmationDetail, type ScrapConfirmationRow, type ScrapStatus,
} from '@/api/scrapConfirmation'
import TableColumnSettings from '@/components/TableColumnSettings.vue'
import { useTableColumns } from '@/composables/useTableColumns'
import { useUserStore } from '@/stores/user'

const user = useUserStore()
const columnSettings = useTableColumns({
  accountKey: () => user.user?.id, pageKey: 'qc-scrap-confirmation',
  columns: [
    { key: 'task_card_no', label: '任务卡号', minWidth: 156 },
    { key: 'product_name', label: '产品名称', minWidth: 150 },
    { key: 'product_code', label: '产品编码', minWidth: 132 },
    { key: 'drawing_no', label: '图号', minWidth: 116 },
    { key: 'apply_qty', label: '申报数量', minWidth: 104 },
    { key: 'applicant', label: '申请人', minWidth: 96 },
    { key: 'created_at', label: '申请时间', minWidth: 168 },
    { key: 'decision', label: '判定结果', minWidth: 104 },
    { key: 'receipt_state', label: '回传状态', minWidth: 120 },
  ],
})
const visibleColumns = columnSettings.visibleColumns
function scrapCell(row: ScrapConfirmationRow, key: string): string {
  if (key === 'apply_qty') return quantityLabel(row.declared_quantity, row.unit)
  if (key === 'created_at') return dateLabel(row.declared_at)
  const value = (row as unknown as Record<string, unknown>)[key]
  return value === null || value === undefined || value === '' ? '—' : String(value)
}
const statusLabels: Record<ScrapStatus, string> = { PENDING: '待确认', REVIEW: '待复判', COMPLETED: '已完成' }
const tabs = (Object.keys(statusLabels) as ScrapStatus[]).map((value) => ({ value, label: statusLabels[value] }))
const isStatus = (value: unknown): value is ScrapStatus => tabs.some((tab) => tab.value === value)
const pageSizes = [20, 30, 50, 100]
const route = useRoute()
const router = useRouter()
const workspacePath = route.path
const status = computed(() => isStatus(route.query.status) ? route.query.status : 'PENDING')
const scannedCard = computed(() => typeof route.query.task_card === 'string' ? route.query.task_card.trim() : '')
const page = computed(() => {
  const value = Number(route.query.page)
  return Number.isSafeInteger(value) && value > 0 ? value : 1
})
const pageSize = computed(() => {
  const value = Number(route.query.pageSize)
  return pageSizes.includes(value) ? value : pageSizes[0]
})
const scanInput = ref('')
const rows = ref<ScrapConfirmationRow[]>([])
const total = ref(0)
const loading = ref(false)
const loadError = ref('')
let listRequest = 0

function applyQuery(patch: LocationQueryRaw, reloadIfSame = false) {
  if (route.path !== workspacePath) return
  const target = { path: route.path, query: { ...route.query, ...patch }, hash: route.hash }
  if (router.resolve(target).fullPath !== route.fullPath) void router.replace(target)
  else if (reloadIfSame) void loadRows()
}

function scan() { applyQuery({ task_card: scanInput.value.trim() || undefined, page: undefined }, true) }
function clearScan() { scanInput.value = ''; scan() }
function changeStatus(value: unknown) {
  if (isStatus(value) && value !== status.value) applyQuery({ status: value === 'PENDING' ? undefined : value, page: undefined })
}
function changePage(value: number) { applyQuery({ page: value === 1 ? undefined : String(value) }) }
function changePageSize(value: number) { applyQuery({ page: undefined, pageSize: value === pageSizes[0] ? undefined : String(value) }) }

async function loadRows() {
  const requestId = ++listRequest
  loadError.value = ''
  loading.value = true
  rows.value = []
  try {
    const response = await listScrapConfirmations({ status: status.value, task_card: scannedCard.value || undefined, page: page.value, pageSize: pageSize.value })
    if (requestId !== listRequest) return
    total.value = response.total
    const lastPage = Math.max(1, Math.ceil(response.total / pageSize.value))
    if (page.value > lastPage) changePage(lastPage)
    else rows.value = response.records
  } catch (error) {
    if (requestId !== listRequest) return
    // 操作移走末页最后一行时，标准分页会返回 404，而非空记录。
    if (page.value > 1 && isAxiosError(error) && error.response?.status === 404) {
      changePage(1)
      return
    }
    total.value = 0
    loadError.value = scrapError(error, '报废记录加载失败')
  } finally {
    if (requestId === listRequest) loading.value = false
  }
}

watch(scannedCard, (value) => { scanInput.value = value }, { immediate: true })
watch([status, scannedCard, page, pageSize], () => {
  if (route.path === workspacePath) void loadRows()
}, { immediate: true })

const dialogVisible = ref(false)
const dialogAction = ref<ScrapAction | 'view'>('view')
const selectedRow = ref<ScrapConfirmationRow>()
const detail = ref<ScrapConfirmationDetail>()
const detailLoading = ref(false)
const detailError = ref('')
const submissionError = ref('')
const submitting = ref(false)
const quantity = ref('')
const reason = ref('')
let detailRequest = 0
let disposed = false

const dialogTitle = computed(() => {
  switch (dialogAction.value) {
    case 'confirm': return selectedRow.value?.status === 'REVIEW' ? '复判确认' : '确认报废'
    case 'transfer': return '转复判'
    case 'reject': return '复判驳回'
    default: return '报废确认详情'
  }
})
const reasonLabel = computed(() => dialogAction.value === 'transfer' ? '转复判原因' : dialogAction.value === 'reject' ? '驳回原因' : '确认原因')
const canSubmit = computed(() => !!detail.value && detail.value.status === selectedRow.value?.status && detail.value.status !== 'COMPLETED' && dialogAction.value !== 'view')

function openRecord(row: ScrapConfirmationRow, action: ScrapAction | 'view') {
  selectedRow.value = row
  dialogAction.value = action
  reason.value = ''
  quantity.value = ''
  submissionError.value = ''
  dialogVisible.value = true
  void loadDetail()
}

async function loadDetail() {
  const record = selectedRow.value
  if (!record) return
  const requestId = ++detailRequest
  detail.value = undefined
  detailError.value = ''
  detailLoading.value = true
  try {
    const result = await getScrapConfirmation(record.id)
    if (requestId !== detailRequest) return
    detail.value = result
    if (dialogAction.value !== 'view' && result.status !== record.status) {
      submissionError.value = '该记录状态已变化，列表已刷新，请重新选择操作。'
      void loadRows()
    }
  } catch (error) {
    if (requestId === detailRequest) detailError.value = scrapError(error, '报废详情加载失败')
  } finally {
    if (requestId === detailRequest) detailLoading.value = false
  }
}

function clearDialog() { ++detailRequest; selectedRow.value = undefined; detail.value = undefined }
onBeforeUnmount(() => { disposed = true; ++listRequest; ++detailRequest })

// 转成千分位整数后比较，避免浮点边界改变数量校验结果。
function thousandths(value: string): bigint | null {
  const match = /^(\d+)(?:\.(\d{1,3}))?$/.exec(value)
  return match ? BigInt(match[1]) * 1000n + BigInt((match[2] ?? '').padEnd(3, '0')) : null
}

async function submit() {
  const record = detail.value
  const action = dialogAction.value
  if (!record || action === 'view' || !canSubmit.value || submitting.value || record.status === 'COMPLETED') return
  submissionError.value = ''
  const note = reason.value.trim()
  if (!note) { submissionError.value = `${reasonLabel.value}不能为空`; return }
  if (Array.from(note).length > 500) { submissionError.value = `${reasonLabel.value}不能超过 500 字`; return }
  let command: ScrapCommand
  if (action === 'confirm') {
    const raw = quantity.value.trim()
    const confirmed = thousandths(raw)
    const declared = thousandths(record.declared_quantity)
    if (confirmed === null || confirmed <= 0n) { submissionError.value = '确认数量必须是大于 0 的数字，最多保留 3 位小数'; return }
    if (declared === null || confirmed > declared) { submissionError.value = '确认数量不得超过申报数量'; return }
    command = { action, reason: note, confirmed_quantity: raw, expected_status: record.status }
  } else {
    command = { action, reason: note }
  }
  submitting.value = true
  try {
    const result = await submitScrapAction(record.id, command)
    if (disposed) return
    dialogVisible.value = false
    const resultLabel = action === 'transfer' ? '已转复判' : action === 'reject' ? '已驳回' : '已确认报废'
    ElMessage.success(result.simulation_receipt ? `${resultLabel}，已记录模拟回传` : resultLabel)
    void loadRows()
  } catch (error) {
    if (disposed) return
    if (isAxiosError(error) && error.response?.status === 409) {
      // 并发变更后禁止重发同一个动作；刷新列表供用户重新选择。
      submissionError.value = scrapError(error, '记录状态已变化，请关闭后重新选择。')
      selectedRow.value = undefined
      void loadRows()
    } else {
      submissionError.value = scrapError(error, '提交失败，请重试')
    }
  } finally {
    submitting.value = false
  }
}

const dateFormatter = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai', dateStyle: 'short', timeStyle: 'medium' })
function dateLabel(value: string | null) {
  const date = value ? new Date(value) : null
  return date && !Number.isNaN(date.getTime()) ? dateFormatter.format(date) : '—'
}
function quantityLabel(value: string | null, unit: string) { return value == null ? '—' : `${value}${unit ? ` ${unit}` : ''}` }
function decisionLabel(value: ScrapConfirmationRow['decision']) { return value === 'CONFIRMED' ? '已确认' : value === 'REJECTED' ? '已驳回' : '—' }
function auditLabel(action: string, fromStatus: ScrapStatus) {
  return action === 'TRANSFER' ? '转复判' : action === 'REJECT' ? '复判驳回' : fromStatus === 'REVIEW' ? '复判确认' : '确认报废'
}
</script>

<style scoped>
/* Hallmark · shape: app screen · genre: modern-minimal · theme: QMS tokens · signature: task-card queue · v2.0.0 */
/* Critique: task-card lookup and its queue share one workspace; decision actions remain on each row. */
.scrap-workspace {
  min-width: 0;
}
.scrap-tabs {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}
.scrap-tabs :deep(.el-tabs__header) {
  margin: 0 20px;
}
.scrap-tabs :deep(.el-tabs__content) {
  flex: 1;
  min-height: 0;
}
.scrap-tabs :deep(.el-tab-pane) {
  height: 100%;
}
.scrap-toolbar {
  min-height: 58px;
  height: auto;
  padding-block: 8px;
  box-sizing: border-box;
  flex-wrap: wrap;
  border-bottom: 0;
}
.scrap-scanner {
  width: min(280px, 100%);
}
.scrap-mode {
  margin-inline-start: auto;
}
.scrap-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}
.scrap-actions :deep(.el-button + .el-button) {
  margin-inline-start: 0;
}
.scrap-pager {
  min-width: 0;
  overflow-x: auto;
}
.scrap-form,
.scrap-error {
  margin-block-start: 16px;
}
.scrap-workspace :deep(:focus-visible),
.scrap-dialog :deep(:focus-visible) {
  outline: 2px solid var(--el-color-primary-dark-2);
  outline-offset: 2px;
}
</style>
