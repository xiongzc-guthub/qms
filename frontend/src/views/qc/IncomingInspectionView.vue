<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import request, { unwrapDetail } from '@/api/request'
import type { InspectionAttachmentScope } from '@/api/inspectionAttachments'
import InspectionAttachmentDialog from '@/components/InspectionAttachmentDialog.vue'
import TableColumnSettings from '@/components/TableColumnSettings.vue'
import { useTableColumns } from '@/composables/useTableColumns'
import { useUserStore } from '@/stores/user'

const endpoint = '/qc/incoming/inspections/'
type Outcome = 'OK' | 'NG'
type OrderStatus = 'PENDING' | Outcome
interface Inspection {
  id: number
  number: string
  status: OrderStatus
  po_number: string
  project_name: string
  material_code: string
  material_name: string
  supplier_code: string
  supplier_name: string
  lot_no: string
  sampled_at: string | null
  received_qty: number | string
  completed_at: string | null
}
interface InspectItem {
  id: number
  name: string
  category_name: string
  value_type: string
  tool: string
  standard: string
  lower_limit: string | number | null
  upper_limit: string | number | null
  unit: string
  is_key: boolean
}
interface Reading {
  value: string
  result: Outcome | ''
}
interface SavedReading extends Reading { result: Outcome }
interface Sample {
  id: number
  number: number | string
  result: Outcome | ''
  recorded_at: string | null
  results: Record<number, SavedReading>
}
interface Method {
  id: number
  method_name: string
  sample_count: number
  result: Outcome | ''
  items: InspectItem[]
  samples: Sample[]
}
interface Detail extends Inspection { methods: Method[] }
interface Envelope<T> { code: number; msg?: string; data: T }
interface InspectionPage { records: Inspection[]; total: number }
interface Filters {
  search: string
  start_date: string
  end_date: string
  status: OrderStatus | ''
  include_completed: boolean
}

const route = useRoute()
const router = useRouter()
const blankFilters = (): Filters => ({ search: '', start_date: '', end_date: '', status: '', include_completed: false })
const filters = reactive(blankFilters())
const applied = ref(blankFilters())
const rows = ref<Inspection[]>([])
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const listLoading = ref(false)
const listError = ref('')
const filterError = ref('')
const detail = ref<Detail | null>(null)
const detailLoading = ref(false)
const detailError = ref('')
const methodId = ref<number>()
const sampleId = ref<number>()
const draft = ref<Record<number, Reading>>({})
const reason = ref('')
const saveError = ref('')
const busy = ref(false)
const invalidItemId = ref<number>()
const attachmentVisible = ref(false)
const attachmentTarget = ref<InspectionAttachmentScope & { itemName: string; sampleNumber: Sample['number'] }>()
let listAbort: AbortController | undefined
let detailAbort: AbortController | undefined
let alive = true

const method = computed(() => detail.value?.methods.find((entry) => entry.id === methodId.value))
const sample = computed(() => method.value?.samples.find((entry) => entry.id === sampleId.value))
const locked = computed(() => detail.value?.status !== 'PENDING')
const reentry = computed(() => !!sample.value && (isOutcome(sample.value.result) || !!sample.value.recorded_at))
const dirty = computed(() => !!sample.value && (!!reason.value.trim() || (method.value?.items ?? []).some((item) => {
  const current = draft.value[item.id]
  const saved = sample.value?.results?.[item.id]
  return (item.value_type !== 'SELECT' && (current?.value ?? '') !== (saved?.value ?? ''))
    || (item.value_type !== 'NUMERIC' && (current?.result ?? '') !== (saved?.result ?? ''))
})))
const sampleTotal = computed(() => detail.value?.methods.reduce((count, entry) => count + entry.samples.length, 0) ?? 0)
const sampleRecorded = computed(() => detail.value?.methods.reduce((count, entry) => count + savedCount(entry), 0) ?? 0)
const mayComplete = computed(() => !locked.value && !!detail.value?.methods.length && detail.value.methods.every((entry) =>
  entry.items.length > 0 && entry.samples.length > 0 && entry.samples.length === entry.sample_count && savedCount(entry) === entry.samples.length,
))
const formatter = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'short', timeStyle: 'medium', hour12: false })
const listColumns = [
  { key: 'po_number', label: '采购单号', minWidth: 142 }, { key: 'project_name', label: '项目名称', minWidth: 144 },
  { key: 'material_code', label: '物料编码', minWidth: 140 }, { key: 'material_name', label: '物料名称', minWidth: 172 },
  { key: 'supplier_code', label: '供应商编码', minWidth: 134 }, { key: 'supplier_name', label: '供应商名称', minWidth: 168 },
  { key: 'lot_no', label: '批次号', minWidth: 128 }, { key: 'received_qty', label: '到货数量', minWidth: 100 },
  { key: 'number', label: '质检单号', minWidth: 146 }, { key: 'status', label: '状态', minWidth: 88 },
  { key: 'sampled_at', label: '取样时间', minWidth: 160 }, { key: 'completed_at', label: '完结时间', minWidth: 160 },
] as const
const user = useUserStore()
const columnSettings = useTableColumns({ accountKey: () => user.user?.id, pageKey: 'qc-incoming-inspection', columns: listColumns })
const visibleColumns = columnSettings.visibleColumns

function isOutcome(value: unknown): value is Outcome { return value === 'OK' || value === 'NG' }
function savedCount(entry: Method) { return entry.samples.filter((item) => isOutcome(item.result)).length }
function label(result?: string) { return isOutcome(result) ? result : '待定' }
function tone(result?: string) { return result === 'OK' ? 'success' : result === 'NG' ? 'danger' : 'info' }
function text(value: string | number | null | undefined) { return value === '' || value == null ? '—' : value }
function formatTime(value: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : formatter.format(date)
}
function errorText(error: unknown, fallback: string): string {
  const body = (error as { response?: { data?: unknown } } | null)?.response?.data
  function message(value: unknown): string | undefined {
    if (typeof value === 'string' && value.trim() && !value.trimStart().startsWith('<')) return value
    if (Array.isArray(value)) return value.map(message).filter(Boolean).join('；') || undefined
    if (value && typeof value === 'object') {
      return Object.values(value).map(message).filter(Boolean).join('；') || undefined
    }
  }
  if (body && typeof body === 'object') {
    const data = body as { msg?: unknown; detail?: unknown; data?: unknown }
    return message(data.data) || message(data.detail) || message(data.msg) || message(body) || fallback
  }
  return message(body) || fallback
}

async function loadRows() {
  listAbort?.abort()
  const job = new AbortController()
  listAbort = job
  listLoading.value = true
  listError.value = ''
  try {
    const { search, start_date, end_date, status, include_completed } = applied.value
    const response = await request.get<unknown, Envelope<InspectionPage>>(endpoint, {
      signal: job.signal,
      params: { page: page.value, pageSize: pageSize.value, search: search || undefined, start_date: start_date || undefined,
        end_date: end_date || undefined, status: status || undefined, include_completed: include_completed || undefined },
    })
    if (job.signal.aborted) return
    if (!Array.isArray(response.data?.records)) throw new Error('Invalid inspection page')
    rows.value = response.data.records
    total.value = response.data.total
  } catch (error) {
    if (!job.signal.aborted) listError.value = errorText(error, '质检单列表加载失败，请重试。')
  } finally { if (!job.signal.aborted) listLoading.value = false }
}

function search() {
  filterError.value = ''
  if (filters.start_date && filters.end_date && filters.start_date > filters.end_date) {
    filterError.value = '开始日期不能晚于结束日期。'
    return
  }
  applied.value = { ...filters, search: filters.search.trim(), include_completed: filters.include_completed || isOutcome(filters.status) }
  page.value = 1
  void loadRows()
}
function reset() { Object.assign(filters, blankFilters()); search() }
function changePage(value: number) { page.value = value; void loadRows() }
function changeSize(value: number) { pageSize.value = value; page.value = 1; void loadRows() }
function syncStatus() {
  if (isOutcome(filters.status)) filters.include_completed = true
}
function syncCompleted() {
  if (!filters.include_completed && isOutcome(filters.status)) filters.status = ''
}

function resetDraft() {
  draft.value = Object.fromEntries((method.value?.items ?? []).map(({ id }) => {
    const saved = sample.value?.results?.[id]
    return [id, { value: saved?.value ?? '', result: saved?.result ?? '' }]
  }))
  reason.value = ''
  saveError.value = ''
  invalidItemId.value = undefined
}
function assignDetail(payload: Detail, keepSelection = false) {
  if (!Array.isArray(payload?.methods)) throw new Error('Invalid inspection detail')
  detail.value = payload
  methodId.value = (keepSelection ? payload.methods.find((entry) => entry.id === methodId.value) : undefined)?.id ?? payload.methods[0]?.id
  sampleId.value = (keepSelection ? method.value?.samples.find((entry) => entry.id === sampleId.value) : undefined)?.id ?? method.value?.samples[0]?.id
  resetDraft()
}
async function loadDetail(rawId: unknown) {
  detailAbort?.abort()
  detail.value = null
  detailLoading.value = false
  detailError.value = ''
  methodId.value = undefined
  sampleId.value = undefined
  resetDraft()
  if (rawId == null) return
  const id = Number(rawId)
  if (typeof rawId !== 'string' || !/^\d+$/.test(rawId) || !Number.isSafeInteger(id) || id < 1) {
    detailError.value = '链接中的质检单编号无效，请重新选择质检单。'
    return
  }
  const job = new AbortController()
  detailAbort = job
  detailLoading.value = true
  try {
    const response = await request.get<unknown, Envelope<Detail>>(`${endpoint}${id}/`, { signal: job.signal })
    if (!job.signal.aborted) assignDetail(unwrapDetail<Detail>(response))
  } catch (error) {
    if (!job.signal.aborted) detailError.value = errorText(error, '质检单详情加载失败，可能已不存在或你无权查看。')
  } finally { if (!job.signal.aborted) detailLoading.value = false }
}
watch(() => route.query.inspection, (id) => void loadDetail(id), { immediate: true })
onMounted(loadRows)
onBeforeUnmount(() => { alive = false; listAbort?.abort(); detailAbort?.abort() })

async function confirmDiscard() {
  if (busy.value) return false
  if (!dirty.value) return true
  try {
    await ElMessageBox.confirm('当前样本有未保存的录入，切换后将丢失。', '离开当前样本', {
      confirmButtonText: '放弃修改', cancelButtonText: '继续录入', type: 'warning',
    })
    return true
  } catch { return false }
}
onBeforeRouteUpdate((to, from) => to.query.inspection === from.query.inspection ? true : confirmDiscard())
onBeforeRouteLeave(confirmDiscard)
function selectInspection(row: Inspection) {
  if (busy.value || route.query.inspection === String(row.id)) return
  void router.replace({ query: { ...route.query, inspection: String(row.id) } })
}
function selectMethod(id: string | number) {
  if (Number(id) === methodId.value) return
  methodId.value = Number(id)
  sampleId.value = method.value?.samples[0]?.id
  resetDraft()
}
async function selectSample(row: Sample) {
  if (row.id === sampleId.value || !await confirmDiscard()) return
  sampleId.value = row.id
  resetDraft()
}
function orderRow({ row }: { row: Inspection }) { return row.id === detail.value?.id ? 'selected-row' : '' }
function sampleRow({ row }: { row: Sample }) { return row.id === sampleId.value ? 'selected-row' : '' }
function itemRow({ row }: { row: InspectItem }) { return row.id === invalidItemId.value ? 'invalid-row' : '' }

function openAttachments(item: InspectItem) {
  if (busy.value || !detail.value || !sample.value) return
  attachmentTarget.value = { inspectionId: detail.value.id, sampleId: sample.value.id, itemId: item.id,
    sampleNumber: sample.value.number, itemName: item.name }
  attachmentVisible.value = true
}
watch([() => route.path, () => detail.value?.id, methodId, sampleId], () => { attachmentVisible.value = false })

async function saveSample() {
  if (busy.value || locked.value || !detail.value || !sample.value || !method.value?.items.length) return
  const id = detail.value.id
  const target = sample.value.id
  saveError.value = ''
  invalidItemId.value = undefined
  const results: Record<number, { value?: string; result?: Outcome }> = {}
  for (const item of method.value.items) {
    const entry = draft.value[item.id]
    const value = entry?.value.trim() ?? ''
    const outcome = entry?.result
    if (item.value_type === 'NUMERIC' && /^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)$/.test(value)) {
      results[item.id] = { value }
      continue
    }
    if (item.value_type === 'SELECT' && isOutcome(outcome)) {
      results[item.id] = { result: outcome }
      continue
    }
    if (item.value_type === 'TEXT' && value && isOutcome(outcome)) {
      results[item.id] = { value, result: outcome }
      continue
    }
    invalidItemId.value = item.id
    saveError.value = item.value_type === 'NUMERIC' ? `请录入「${item.name}」的有效数值。`
      : item.value_type === 'SELECT' ? `请选择「${item.name}」的 OK 或 NG。`
        : item.value_type === 'TEXT' ? `请填写「${item.name}」的文本，并选择 OK 或 NG。`
          : `「${item.name}」的判定方式无效。`
    return
  }
  const reentryReason = reason.value.trim()
  if (reentry.value && !reentryReason) { saveError.value = '重录已保存样本时，必须填写重录原因。'; return }
  busy.value = true
  try {
    const response = await request.put<unknown, Envelope<Detail>>(`${endpoint}${id}/samples/${target}/`, {
      results, ...(reentryReason ? { reason: reentryReason } : {}),
    })
    if (!alive) return
    assignDetail(unwrapDetail<Detail>(response), true)
    ElMessage.success('样本结果已保存。')
  } catch (error) { if (alive) saveError.value = errorText(error, '样本保存失败，录入内容已保留。') }
  finally { if (alive) busy.value = false }
}

async function completeInspection() {
  if (busy.value || !mayComplete.value || dirty.value || !detail.value) return
  const id = detail.value.id
  try {
    await ElMessageBox.confirm('完结后将按已保存结果生成总判定，且不能再重录样本。是否确认完结？', '完结来料检验', {
      type: 'warning', confirmButtonText: '确认完结', cancelButtonText: '取消',
    })
  } catch { return }
  if (!alive || busy.value || !mayComplete.value || dirty.value || detail.value?.id !== id) return
  saveError.value = ''
  busy.value = true
  try {
    const response = await request.post<unknown, Envelope<Detail>>(`${endpoint}${id}/complete/`, {})
    if (!alive) return
    assignDetail(unwrapDetail<Detail>(response), true)
    ElMessage.success(`检验已完结，总判定：${label(detail.value?.status)}。`)
    if (rows.value.length === 1 && page.value > 1 && (!applied.value.include_completed || applied.value.status === 'PENDING')) page.value--
    void loadRows()
  } catch (error) { if (alive) saveError.value = errorText(error, '完结失败，请检查所有样本均已保存后重试。') }
  finally { if (alive) busy.value = false }
}
</script>

<template>
  <div class="incoming-inspection" aria-label="来料检验工作台">
    <section class="inspection-panel order-panel" aria-labelledby="incoming-orders">
      <el-form class="order-filters" inline aria-label="质检单筛选" @submit.prevent="search">
        <el-form-item label="开始日期">
          <el-date-picker v-model="filters.start_date" type="date" value-format="YYYY-MM-DD" placeholder="开始日期" aria-label="开始日期" />
        </el-form-item>
        <el-form-item label="结束日期">
          <el-date-picker v-model="filters.end_date" type="date" value-format="YYYY-MM-DD" placeholder="结束日期" aria-label="结束日期" />
        </el-form-item>
        <el-form-item label="检验状态">
          <el-select v-model="filters.status" class="status-filter" aria-label="检验状态" placeholder="全部状态" clearable @change="syncStatus">
            <el-option label="待定" value="PENDING" /><el-option label="OK" value="OK" /><el-option label="NG" value="NG" />
          </el-select>
        </el-form-item>
        <el-form-item label="关键词" class="keyword-filter">
          <el-input v-model="filters.search" aria-label="质检单关键词" placeholder="质检单 / 采购单 / 物料 / 供应商 / 批次" clearable />
        </el-form-item>
        <el-form-item>
          <el-switch v-model="filters.include_completed" active-text="包括已完结" aria-label="包括已完结" @change="syncCompleted" />
        </el-form-item>
        <el-form-item class="filter-actions">
          <el-button type="primary" native-type="submit" :loading="listLoading">查询</el-button>
          <el-button @click="reset">重置</el-button>
          <TableColumnSettings :settings="columnSettings" />
        </el-form-item>
      </el-form>
      <el-alert v-if="filterError" :title="filterError" type="warning" :closable="false" show-icon />
      <div class="panel-heading">
        <h2 id="incoming-orders">已取样质检单</h2>
        <el-pagination v-if="total" small :current-page="page" :page-size="pageSize" :total="total"
          :page-sizes="[10, 20, 30, 50]" :pager-count="5" :disabled="listLoading" layout="total, sizes, prev, pager, next"
          @update:current-page="changePage" @update:page-size="changeSize" />
      </div>
      <div v-if="listError" class="page-feedback" role="alert">
        {{ listError }} <el-button link type="primary" @click="loadRows">重试</el-button>
      </div>
      <div class="order-table">
        <el-table v-loading="listLoading" :data="rows" row-key="id" stripe height="100%" class="qms-table" :row-class-name="orderRow" @row-click="selectInspection">
          <el-table-column type="index" label="序号" :index="(i: number) => (page - 1) * pageSize + i + 1" width="62" />
          <el-table-column v-for="column in visibleColumns" :key="column.key" :prop="column.key" :label="column.label" :min-width="column.minWidth" show-overflow-tooltip>
            <template #default="{ row }">
              <el-button v-if="column.key === 'number'" link type="primary" :aria-current="row.id === detail?.id ? 'true' : undefined" :disabled="busy" @click.stop="selectInspection(row)">
                {{ row.number }}
              </el-button>
              <el-tag v-else-if="column.key === 'status'" :type="tone(row.status)" size="small">{{ label(row.status) }}</el-tag>
              <template v-else-if="column.key === 'sampled_at' || column.key === 'completed_at'">{{ formatTime(row[column.key]) }}</template>
              <template v-else>{{ text(row[column.key]) }}</template>
            </template>
          </el-table-column>
          <template #empty><span v-if="!listLoading">{{ listError ? '列表暂不可用' : '没有符合筛选条件的已取样质检单。' }}</span></template>
        </el-table>
      </div>
    </section>

    <div v-if="detailLoading" class="inspection-panel selection-feedback" role="status">正在加载质检单详情…</div>
    <div v-else-if="detailError" class="inspection-panel selection-feedback" role="alert">
      {{ detailError }} <el-button v-if="!detailError.includes('链接中的')" link type="primary" @click="loadDetail(route.query.inspection)">重试</el-button>
    </div>
    <div v-else-if="!detail" class="inspection-panel selection-feedback">请在上方选择一条已取样质检单。</div>
    <section v-else class="inspection-panel work-panel" aria-label="来料检验明细">
      <div v-if="!method" class="selection-feedback">该质检单没有检查方法，无法录入或完结。</div>
      <template v-else>
        <div class="method-heading">
          <el-tabs :model-value="methodId" class="method-tabs" aria-label="检查方法" :before-leave="confirmDiscard" @update:model-value="selectMethod">
            <el-tab-pane v-for="entry in detail.methods" :key="entry.id" :name="entry.id" :label="entry.method_name" />
          </el-tabs>
          <div class="method-result">方法结果 <el-tag :type="tone(method.result)">{{ label(method.result) }}</el-tag></div>
        </div>
        <div class="method-workspace">
          <section class="method-samples" aria-labelledby="incoming-samples">
            <div class="subheading"><h3 id="incoming-samples">样本列表</h3><span class="muted">{{ savedCount(method) }} / {{ method.sample_count }} 已录</span></div>
            <el-table :data="method.samples" row-key="id" stripe max-height="340" class="qms-table" :row-class-name="sampleRow" @row-click="selectSample">
              <el-table-column prop="number" label="样本号" min-width="80">
                <template #default="{ row }"><el-button link type="primary" :disabled="busy" :aria-current="sampleId === row.id ? 'true' : undefined" :aria-label="`选择样本 ${row.number}`" @click.stop="selectSample(row)">{{ row.number }}</el-button></template>
              </el-table-column>
              <el-table-column label="样本结果" width="98"><template #default="{ row }"><el-tag :type="tone(row.result)" size="small">{{ label(row.result) }}</el-tag></template></el-table-column>
              <el-table-column label="录入时间" min-width="146"><template #default="{ row }">{{ formatTime(row.recorded_at) }}</template></el-table-column>
              <template #empty>该方法没有生成样本。</template>
            </el-table>
          </section>
          <section class="method-items" aria-labelledby="incoming-items">
            <div class="subheading"><h3 id="incoming-items">点检内容<span v-if="sample"> · 样本 {{ sample.number }}</span></h3><span v-if="dirty" class="draft-indicator" role="status">有未保存修改</span></div>
            <div v-if="!sample" class="selection-feedback">请选择一个样本。</div>
            <template v-else>
              <el-table :data="method.items" row-key="id" stripe max-height="340" class="qms-table" :row-class-name="itemRow">
                <el-table-column type="index" label="序号" width="52" />
                <el-table-column label="点检项目" min-width="138">
                  <template #default="{ row }"><strong>{{ row.name }}</strong> <el-tag v-if="row.is_key" type="warning" size="small" effect="plain">关键</el-tag><small v-if="row.category_name || row.tool" class="item-meta">{{ [row.category_name, row.tool].filter(Boolean).join(' / ') }}</small></template>
                </el-table-column>
                <el-table-column label="下限" width="76"><template #default="{ row }">{{ text(row.lower_limit) }}</template></el-table-column>
                <el-table-column label="标准" min-width="125" show-overflow-tooltip><template #default="{ row }">{{ text(row.standard) }}</template></el-table-column>
                <el-table-column label="上限" width="76"><template #default="{ row }">{{ text(row.upper_limit) }}</template></el-table-column>
                <el-table-column label="实测值 / 描述" min-width="135">
                  <template #default="{ row }">
                    <span v-if="row.value_type === 'SELECT'">{{ locked ? text(draft[row.id]?.value) : '—' }}</span>
                    <span v-else-if="locked">{{ text(draft[row.id]?.value) }} {{ row.unit }}</span>
                    <el-input v-else-if="draft[row.id] && ['NUMERIC', 'TEXT'].includes(row.value_type)" v-model="draft[row.id].value" :disabled="busy" maxlength="500" :inputmode="row.value_type === 'NUMERIC' ? 'decimal' : 'text'"
                      :aria-label="`${row.name}实测值或描述`" size="small" :placeholder="row.value_type === 'NUMERIC' ? '录入数值' : '录入描述'">
                      <template v-if="row.unit" #suffix>{{ row.unit }}</template>
                    </el-input>
                  </template>
                </el-table-column>
                <el-table-column label="点检结果" width="125">
                  <template #default="{ row }">
                    <el-tag v-if="locked" :type="tone(draft[row.id]?.result)" size="small">{{ label(draft[row.id]?.result) }}</el-tag>
                    <template v-else-if="row.value_type === 'NUMERIC'">
                      <el-tag v-if="draft[row.id]?.value === sample.results?.[row.id]?.value && isOutcome(sample.results?.[row.id]?.result)"
                        :type="tone(sample.results?.[row.id]?.result)" size="small">{{ sample.results?.[row.id]?.result }}</el-tag>
                      <span v-else class="muted">{{ row.lower_limit == null && row.upper_limit == null ? '未配置限值' : '待自动判定' }}</span>
                    </template>
                    <el-radio-group v-else-if="draft[row.id] && ['SELECT', 'TEXT'].includes(row.value_type)" v-model="draft[row.id].result" :disabled="busy" :aria-label="`${row.name}点检结果`" size="small">
                      <el-radio-button value="OK">OK</el-radio-button><el-radio-button value="NG">NG</el-radio-button>
                    </el-radio-group>
                  </template>
                </el-table-column>
                <el-table-column label="附件" width="82" fixed="right">
                  <template #default="{ row }">
                    <el-button link type="primary" :disabled="busy" :aria-label="`${row.name}附件`" @click.stop="openAttachments(row)">附件</el-button>
                  </template>
                </el-table-column>
                <template #empty>该方法没有配置点检项目。</template>
              </el-table>
              <form v-if="!locked && method.items.length" class="sample-actions" @submit.prevent="saveSample">
                <el-input v-if="reentry" v-model="reason" :disabled="busy" aria-label="重录原因" placeholder="重录原因（必填）" maxlength="500" />
                <el-button type="primary" native-type="submit" :loading="busy" :disabled="reentry && !dirty">
                  {{ reentry ? '保存重录' : '保存样本' }}
                </el-button>
              </form>
            </template>
          </section>
        </div>
      </template>
      <el-alert v-if="saveError" :title="saveError" type="error" show-icon :closable="false" class="mutation-error" />
      <footer class="inspection-summary">
        <span class="muted">{{ detail.methods.length }} 种检查方法 · {{ sampleRecorded }} / {{ sampleTotal }} 个样本已录</span>
        <div class="summary-actions">
          <span v-if="!locked" class="muted">{{ dirty ? '请先保存样本修改' : mayComplete ? '样本均已录入' : '全部样本保存后方可完结' }}</span>
          <strong>总判定</strong>
          <el-tag :type="tone(detail.status)">{{ !locked && sampleRecorded ? '待定 · 草稿' : label(detail.status) }}</el-tag>
          <el-button v-if="!locked" type="primary" :disabled="!mayComplete || dirty" :loading="busy" @click="completeInspection">确认完结</el-button>
        </div>
      </footer>
    </section>
    <InspectionAttachmentDialog v-if="attachmentTarget" v-model="attachmentVisible" :scope="attachmentTarget"
      :sample-number="attachmentTarget.sampleNumber" :item-name="attachmentTarget.itemName" :readonly="locked" />
  </div>
</template>

<style scoped>
.incoming-inspection { display: grid; align-content: start; gap: 12px; min-width: 0; padding: 12px; min-height: 100%; box-sizing: border-box; background: var(--el-fill-color-light); }
.inspection-panel { min-width: 0; background: var(--el-bg-color); border: 1px solid var(--el-border-color-lighter); border-radius: 5px; }
.order-filters { display: flex; flex-wrap: wrap; gap: 10px 16px; align-items: center; padding: 14px 16px; border-bottom: 1px solid var(--el-border-color-lighter); }
.order-filters :deep(.el-form-item) { margin: 0; }
.order-filters :deep(.el-date-editor) { width: 146px; }
.status-filter { width: 112px; }
.keyword-filter { flex: 1 1 238px; max-width: 385px; }
.filter-actions { margin-inline-start: auto !important; }
.panel-heading, .subheading { display: flex; justify-content: space-between; flex-wrap: wrap; align-items: center; gap: 8px; min-height: 35px; padding: 7px 14px; }
.panel-heading h2, .subheading h3 { margin: 0; font-size: 14px; font-weight: 600; }
.subheading h3 span, .muted { font-size: 13px; font-weight: 400; color: var(--el-text-color-secondary); }
.order-table { height: clamp(172px, 26vh, 285px); }
.page-feedback, .selection-feedback { padding: 16px; color: var(--el-text-color-secondary); }
.selection-feedback { text-align: center; }
.method-heading { display: flex; align-items: center; gap: 12px; padding: 0 14px; border-bottom: 1px solid var(--el-border-color-lighter); }
.method-tabs { flex: 1; min-width: 0; }
.method-tabs :deep(.el-tabs__header) { margin-bottom: 0; }
.method-tabs :deep(.el-tabs__nav-wrap::after) { height: 0; }
.method-result { display: flex; align-items: center; gap: 7px; white-space: nowrap; font-size: 13px; }
.method-workspace { display: grid; grid-template-columns: minmax(260px, 30fr) minmax(0, 70fr); gap: 0; }
.method-samples, .method-items { min-width: 0; }
.method-samples { border-inline-end: 1px solid var(--el-border-color-lighter); }
.order-table :deep(.el-table__row), .method-samples :deep(.el-table__row) { cursor: pointer; }
.incoming-inspection :deep(.selected-row > td.el-table__cell) { background: var(--el-color-primary-light-9) !important; }
.incoming-inspection :deep(.invalid-row > td.el-table__cell) { background: var(--el-color-danger-light-9) !important; }
.item-meta { display: block; overflow-wrap: anywhere; color: var(--el-text-color-secondary); }
.sample-actions { display: flex; justify-content: flex-end; align-items: center; gap: 8px; padding: 12px 14px; }
.sample-actions .el-input { max-width: 340px; }
.measurement-note { margin: 8px 14px 0; }
.draft-indicator { color: var(--el-color-warning-dark-2); font-size: 13px; }
.mutation-error { margin-top: 4px; }
.inspection-summary, .summary-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 9px; }
.inspection-summary { justify-content: space-between; padding: 12px 14px; border-top: 1px solid var(--el-border-color-lighter); }
.summary-actions { margin-inline-start: auto; }
@media (max-width: 960px) {
  .method-workspace { grid-template-columns: minmax(0, 1fr); }
  .method-samples { border-inline-end: 0; border-bottom: 1px solid var(--el-border-color-lighter); }
}
</style>
