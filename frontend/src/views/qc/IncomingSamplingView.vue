<template>
  <div class="qms-page incoming-page">
    <div class="page-heading">
      <h1>来料取样</h1>
      <p>登记采购到货，并在到货行内按检查方法取样。</p>
    </div>
    <div class="qms-toolbar arrival-toolbar">
      <div class="toolbar-left">
        <el-input v-model="keyword" class="query-control" aria-label="搜索采购到货" placeholder="采购单号 / 物料 / 供应商 / 批次"
          :disabled="submitting" clearable @keyup.enter="search" @clear="search" />
        <el-select v-model="status" class="status-control" aria-label="取样状态" placeholder="全部状态" :disabled="submitting" clearable @change="search">
          <el-option label="待取样" value="UNSAMPLED" /><el-option label="已取样" value="SAMPLED" />
        </el-select>
        <el-button :disabled="submitting" @click="search">查询</el-button><el-button :disabled="submitting" @click="reset">重置</el-button>
      </div>
      <div class="qms-toolbar__right toolbar-right">
        <TableColumnSettings :settings="columnSettings" />
        <el-button type="primary" :disabled="submitting" @click="openArrivalEditor">手工登记到货</el-button>
      </div>
    </div>
    <div v-if="recentInspection" class="receipt-banner" role="status">
      <span>取样已完成，检验单 {{ recentInspection.number }}。</span>
      <RouterLink :to="inspectionLocation(recentInspection.id)" class="text-link">去检验</RouterLink>
      <el-button link @click="recentInspection = null">关闭提示</el-button>
    </div>
    <div class="arrival-table">
      <el-table v-loading="loading" :data="rows" :expand-row-keys="expandedKeys" row-key="id" class="qms-table"
        border stripe height="100%" @expand-change="onExpandChange">
        <el-table-column type="expand" width="45">
          <template #default="{ row }">
            <section v-if="row.id === sampling.rowId" class="sample-detail" :aria-label="`采购单 ${row.po_number} 的取样设置`">
              <div class="sample-heading">
                <h2>{{ row.material_name || row.material_code }}的取样</h2>
                <span>到货 {{ sampling.quantity ?? row.received_qty }} 件</span>
              </div>
              <el-skeleton v-if="sampling.loading && !sampling.categories.length" :rows="3" />
              <div v-else-if="sampled(row)" class="sample-empty">
                已生成检验单 {{ row.inspection_number || '' }}。
                <RouterLink v-if="row.inspection_id" :to="inspectionLocation(row.inspection_id)" class="text-link">去检验</RouterLink>
              </div>
              <template v-else>
                <el-alert v-if="sampling.error" :title="sampling.error" type="error" :closable="false" show-icon class="sample-error" />
                <div v-if="sampling.loadFailed" class="sample-empty">
                  <el-button @click="openSampling(row, true)">重新加载取样配置</el-button>
                </div>
                <div v-else-if="!sampling.categories.length" class="sample-empty">
                  没有可用的检验类别。请先维护并启用该物料或通用的来料检验内容，并在检验类别定义中归属「来料检」。
                </div>
                <form v-else class="sample-form" @submit.prevent="submitSampling(row)">
                  <div class="category-picker">
                    <label for="sampling-category">检验类别</label>
                    <el-select id="sampling-category" :model-value="sampling.categoryId" :disabled="submitting || sampling.methodsLoading"
                      placeholder="选择检验类别" style="width: 220px" aria-label="检验类别" @update:model-value="(value: unknown) => chooseCategory(row, typeof value === 'number' ? value : null)">
                      <el-option v-for="item in sampling.categories" :key="item.id" :label="item.name" :value="item.id" />
                    </el-select>
                    <span class="sample-hint">不同检验类别对应不同检验方法，选定后再确认取样数量。</span>
                  </div>
                  <div v-if="!sampling.methods.length" class="sample-empty">
                    该检验类别下没有可用的检验方法。请先维护并启用对应的检验内容及点检项目。
                  </div>
                  <template v-if="sampling.methods.length">
                  <p class="sample-hint">按比例建议，可手改。每种方法不超过到货数量；无比例时请手工填写，非必检方法填 0 表示不取样。</p>
                  <div class="methods-grid">
                    <div v-for="method in sampling.methods" :key="method.id" class="method-row">
                      <div class="method-info">
                        <div class="method-heading">
                          <h3>{{ method.name }}</h3>
                          <el-tag size="small" :type="isRequired(method) ? 'primary' : 'info'" effect="plain">
                            {{ isRequired(method) ? '必检' : '非必检' }}
                          </el-tag>
                        </div>
                        <ul class="method-sections">
                          <li v-for="(section, index) in method.sections" :key="index">
                            <span>{{ section.category_name }}（{{ section.required ? '必检' : '非必检' }}）</span>
                            <span>{{ section.ratio_percent == null ? '未设比例' : `比例 ${section.ratio_percent}%` }}{{ section.suggested_count == null ? '' : `，建议 ${section.suggested_count} 件` }}</span>
                            <span v-if="!section.item_names?.length" class="field-error">未配置启用的点检项目</span>
                          </li>
                        </ul>
                      </div>
                      <div class="method-count">
                        <label :for="`sample-count-${row.id}-${method.id}`">取样数量</label>
                        <el-input :id="`sample-count-${row.id}-${method.id}`" :model-value="sampling.counts[method.id]"
                          :aria-label="`${method.name}取样数量`" inputmode="numeric" :disabled="submitting"
                          :aria-invalid="!!sampling.methodErrors[method.id]" :aria-describedby="`sample-hint-${row.id}-${method.id}`"
                          @update:model-value="(value: string) => setCount(method.id, value)" />
                        <div :id="`sample-hint-${row.id}-${method.id}`" :class="{ 'field-error': sampling.methodErrors[method.id] }" class="sample-hint">
                          {{ sampling.methodErrors[method.id] || (method.suggested_count == null ? '未设比例，请填写数量' : `方法建议 ${method.suggested_count} 件`) }}
                        </div>
                      </div>
                    </div>
                  </div>
                  </template>
                  <div class="sample-actions">
                    <el-button v-if="sampling.error" :disabled="submitting" @click="openSampling(row, true)">刷新取样配置</el-button>
                    <el-button :disabled="submitting" @click="closeSampling">取消</el-button>
                    <el-button type="primary" native-type="submit" :loading="submitting">确认取样</el-button>
                  </div>
                </form>
              </template>
            </section>
          </template>
        </el-table-column>
        <el-table-column v-for="column in visibleColumns" :key="column.key" :prop="column.key" :label="column.label"
          :width="column.width" :min-width="column.minWidth" :show-overflow-tooltip="true">
          <template #default="{ row }">
            <el-tag v-if="column.key === 'status'" :type="sampled(row) ? 'success' : 'info'" size="small">{{ sampled(row) ? '已取样' : '待取样' }}</el-tag>
            <template v-else>{{ cellText(row, column.key) }}</template>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="112" fixed="right">
          <template #default="{ row }">
            <RouterLink v-if="sampled(row) && row.inspection_id" :to="inspectionLocation(row.inspection_id)" class="text-link">去检验</RouterLink>
            <span v-else-if="sampled(row)">已取样</span>
            <el-button v-else link type="primary" :disabled="submitting" :aria-expanded="row.id === sampling.rowId" @click="toggleSampling(row)">
              {{ row.id === sampling.rowId ? '收起取样' : '取样' }}
            </el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div v-if="listError" class="table-feedback" role="alert">{{ listError }} <el-button link type="primary" @click="load">重试</el-button></div>
          <div v-else-if="!loading" class="table-feedback">
            <template v-if="appliedKeyword || status">没有符合条件的到货记录。 <el-button link type="primary" @click="reset">清除筛选</el-button></template>
            <template v-else>尚无到货记录。 <el-button link type="primary" @click="openArrivalEditor">手工登记到货</el-button></template>
          </div>
        </template>
      </el-table>
    </div>
    <div class="qms-pager arrival-pager">
      <el-pagination :current-page="page" :page-size="pageSize" :total="total" :page-sizes="pageSizes" :pager-count="5"
        layout="total, sizes, prev, pager, next" :disabled="loading || submitting"
        @update:current-page="changePage" @update:page-size="changePageSize" />
    </div>

    <el-dialog v-model="editorVisible" title="手工登记采购到货" width="min(680px, calc(100% - 24px))"
      :close-on-click-modal="false" :show-close="!saving" :close-on-press-escape="!saving" destroy-on-close>
      <div class="arrival-editor">
        <el-alert v-if="editorError" :title="editorError" type="error" show-icon :closable="false" class="sample-error" />
        <el-form :model="form" label-width="110px" :disabled="saving" @submit.prevent="saveArrival">
          <el-form-item label="采购单号" prop="po_number" required :error="fieldErrors.po_number">
            <el-input v-model="form.po_number" :maxlength="64" @input="clearFieldError('po_number')" />
          </el-form-item>
          <el-form-item label="项目名称" prop="project_name" :error="fieldErrors.project_name">
            <el-input v-model="form.project_name" :maxlength="128" @input="clearFieldError('project_name')" />
          </el-form-item>
          <el-form-item label="产品物料" prop="material" required :error="fieldErrors.material">
            <el-select :model-value="form.material" remote filterable clearable class="material-select" placeholder="搜索物料编码或名称"
              :loading="materialLookup.loading" :remote-method="lookupMaterials" @focus="lookupMaterials('')" @update:model-value="chooseMaterial">
              <el-option v-for="option in materialOptions" :key="option.id" :label="materialLabel(option)" :value="option.id" />
            </el-select>
            <div v-if="materialLookup.error" class="field-error field-note" role="alert">
              {{ materialLookup.error }} <el-button link type="primary" @click="lookupMaterials(materialLookup.term)">重试</el-button>
            </div>
          </el-form-item>
          <el-form-item label="供应商编码" prop="supplier_code" required :error="fieldErrors.supplier_code">
            <el-select :model-value="form.supplier_code || undefined" remote filterable clearable class="material-select"
              placeholder="搜索供应商编码或名称" aria-label="搜索供应商编码或名称" :loading="supplierLookup.loading" :remote-method="lookupSuppliers"
              @visible-change="openSupplierOptions" @update:model-value="chooseSupplier">
              <el-option v-for="option in supplierOptions" :key="option.id" :label="`${option.code} / ${option.name}`" :value="option.code" />
            </el-select>
            <div v-if="supplierLookup.error" class="field-error field-note" role="alert">
              {{ supplierLookup.error }} <el-button link type="primary" @click="lookupSuppliers(supplierLookup.term)">重试</el-button>
            </div>
          </el-form-item>
          <el-form-item label="供应商名称">
            <el-input :model-value="form.supplier_name" readonly />
          </el-form-item>
          <el-form-item label="预计到货日期" prop="expected_date" :error="fieldErrors.expected_date">
            <el-date-picker v-model="form.expected_date" type="date" value-format="YYYY-MM-DD" @change="clearFieldError('expected_date')" />
          </el-form-item>
          <el-form-item label="到货数量" prop="received_qty" required :error="fieldErrors.received_qty">
            <el-input v-model="form.received_qty" inputmode="numeric" @input="clearFieldError('received_qty')" />
          </el-form-item>
          <el-form-item label="实际到货时间" prop="received_at" required :error="fieldErrors.received_at">
            <el-date-picker v-model="form.received_at" type="datetime" @change="clearFieldError('received_at')" />
          </el-form-item>
          <el-form-item label="到货批次" prop="lot_no" :error="fieldErrors.lot_no">
            <el-input v-model="form.lot_no" :maxlength="64" @input="clearFieldError('lot_no')" />
          </el-form-item>
        </el-form>
      </div>
      <template #footer>
        <el-button :disabled="saving" @click="editorVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveArrival">保存到货记录</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { ElMessage } from 'element-plus'
import { isAxiosError } from 'axios'
import request from '@/api/request'
import TableColumnSettings from '@/components/TableColumnSettings.vue'
import { useTableColumns } from '@/composables/useTableColumns'
import { useUserStore } from '@/stores/user'

type Arrival = {
  id: number; po_number: string; project_name: string; material: number; material_code: string; material_name: string;
  material_spec: string; supplier_code: string; supplier_name: string; expected_date: string | null; received_qty: number;
  received_at: string; lot_no: string; inspection_id: number | null; inspection_number: string | null;
  sampled_at: string | null; status?: 'UNSAMPLED' | 'SAMPLED';
}
type MethodSection = { category_name: string; required: boolean; ratio_percent: number | string | null; suggested_count: number | null; item_names: string[] }
type SamplingMethod = { id: number; name: string; sections: MethodSection[]; suggested_count: number | null }
type SamplingCategory = { id: number; code: string; name: string }
type SampleDraft = { categories: SamplingCategory[]; category_id: number | null; methods: SamplingMethod[]; received_qty: number; fingerprint?: string }
type Inspection = { id: number; number: string }
type MaterialOption = { id: number; code: string; name: string; status: string }
type Page<T> = { records: T[]; total: number }
type TableColumn = { key: keyof Arrival; label: string; minWidth?: number; width?: number; visible?: boolean }
type RecordData = Record<string, unknown>

const endpoint = '/qc/incoming/arrivals/'
const pageSizes = [20, 30, 50, 100]
const columns: TableColumn[] = [
  { key: 'po_number', label: '采购单号', minWidth: 128 }, { key: 'project_name', label: '项目名称', minWidth: 132 },
  { key: 'material_name', label: '产品名称', minWidth: 142 }, { key: 'material_code', label: '产品编号', minWidth: 122 },
  { key: 'material_spec', label: '产品规格', minWidth: 160 }, { key: 'supplier_code', label: '供应商编码', minWidth: 115 },
  { key: 'expected_date', label: '预计到货日期', minWidth: 120 }, { key: 'received_qty', label: '到货数量', width: 92 },
  { key: 'received_at', label: '到货时间', minWidth: 158 }, { key: 'sampled_at', label: '取样时间', minWidth: 158 },
  { key: 'status', label: '取样状态', width: 90 }, { key: 'inspection_number', label: '检验单号', minWidth: 126 },
  { key: 'lot_no', label: '到货批次', minWidth: 112, visible: false },
  { key: 'supplier_name', label: '供应商名称', minWidth: 135, visible: false },
]
const user = useUserStore()
const columnSettings = useTableColumns({ accountKey: () => user.user?.id, pageKey: 'qc-incoming-sampling', columns })
const { visibleColumns } = columnSettings
const rows = ref<Arrival[]>([])
const keyword = ref('')
const appliedKeyword = ref('')
const status = ref('')
const page = ref(1)
const pageSize = ref(30)
const total = ref(0)
const loading = ref(false)
const listError = ref('')
const submitting = ref(false)
const recentInspection = ref<Inspection | null>(null)
const formatter = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
let alive = true
let listSequence = 0

function record(value: unknown): RecordData | undefined {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? value as RecordData : undefined
}
class BusinessError extends Error {
  constructor(readonly data: RecordData) { super('请求失败') }
}
function unwrap<T>(response: unknown): T {
  const body = record(response)
  if (typeof body?.code !== 'number') return response as T
  if (body.code !== 0) throw new BusinessError(body)
  return body.data as T
}
function errorBody(error: unknown) {
  if (error instanceof BusinessError) return error.data
  return isAxiosError(error) ? record(error.response?.data) : undefined
}
function messages(value: unknown): string[] {
  if (typeof value === 'string') return value.trim() ? [value] : []
  if (Array.isArray(value)) return value.flatMap(messages)
  return Object.values(record(value) ?? {}).flatMap(messages)
}
function errorMessage(error: unknown, fallback: string) {
  const body = errorBody(error)
  return messages(body?.msg ?? body?.detail ?? body?.non_field_errors ?? body).join('；') || fallback
}
async function getPage<T>(url: string, params: RecordData) {
  const result = unwrap<Page<T>>(await request.get<unknown, unknown>(url, { params }))
  if (!Array.isArray(result?.records) || typeof result.total !== 'number') throw new Error('分页格式无效')
  return result
}
function sampled(row: Arrival) { return row.status === 'SAMPLED' || row.inspection_id != null || !!row.sampled_at }
function cellText(row: Arrival, key: keyof Arrival) {
  const value = row[key]
  if (key === 'received_at' || key === 'sampled_at') {
    const date = new Date(String(value ?? ''))
    return Number.isNaN(date.getTime()) ? '—' : formatter.format(date)
  }
  return value == null || value === '' ? '—' : String(value)
}
function inspectionLocation(id: number) { return { path: '/qc/incoming/inspection', query: { inspection: String(id) } } }
async function load() {
  const sequence = ++listSequence
  loading.value = true
  listError.value = ''
  try {
    const result = await getPage<Arrival>(endpoint, {
      page: page.value, pageSize: pageSize.value, search: appliedKeyword.value || undefined, status: status.value || undefined,
    })
    if (!alive || listSequence !== sequence) return
    rows.value = result.records
    total.value = result.total
  } catch (error) {
    if (!alive || listSequence !== sequence) return
    if (page.value > 1 && isAxiosError(error) && error.response?.status === 404) {
      page.value = 1
      void load()
      return
    }
    rows.value = []
    total.value = 0
    listError.value = errorMessage(error, '加载采购到货记录失败。')
  } finally { if (alive && sequence === listSequence) loading.value = false }
}
function search() { if (!submitting.value) { closeSampling(); appliedKeyword.value = keyword.value.trim(); page.value = 1; void load() } }
function reset() { keyword.value = ''; status.value = ''; search() }
function changePage(next: number) { if (next !== page.value && !submitting.value) { closeSampling(); page.value = next; void load() } }
function changePageSize(next: number) { if (next !== pageSize.value && !submitting.value) { closeSampling(); pageSize.value = next; page.value = 1; void load() } }

const sampling = reactive({ rowId: null as number | null, quantity: null as number | null, fingerprint: undefined as string | undefined,
  categories: [] as SamplingCategory[], categoryId: null as number | null, methodsLoading: false,
  methods: [] as SamplingMethod[], counts: {} as Record<number, string>, methodErrors: {} as Record<number, string>,
  loading: false, loadFailed: false, error: '' })
const expandedKeys = computed(() => sampling.rowId === null ? [] : [sampling.rowId])
let sampleSequence = 0
function closeSampling() { sampleSequence++; sampling.rowId = null }
function samplingUrl(id: number) { return `${endpoint}${id}/sampling/` }
function isRequired(method: SamplingMethod) { return method.sections.some((section) => section.required) }
function onExpandChange(row: Arrival, expanded: Arrival[]) {
  if (submitting.value) return
  if (expanded.some((item) => item.id === row.id)) void openSampling(row)
  else if (sampling.rowId === row.id) closeSampling()
}
function toggleSampling(row: Arrival) {
  if (submitting.value) return
  if (sampling.rowId === row.id) closeSampling()
  else void openSampling(row)
}
async function openSampling(row: Arrival, reload = false) {
  if (submitting.value || (!reload && sampling.rowId === row.id)) return
  const sequence = ++sampleSequence
  sampling.rowId = row.id
  sampling.quantity = null
  sampling.fingerprint = undefined
  sampling.categories = []
  sampling.categoryId = null
  sampling.methodsLoading = false
  sampling.methods = []
  sampling.counts = {}
  sampling.methodErrors = {}
  sampling.error = ''
  sampling.loadFailed = false
  sampling.loading = !sampled(row)
  if (sampled(row)) return
  try {
    const draft = await loadSamplingDraft(row.id, null, sequence)
    if (!draft) return
    sampling.categories = draft.categories
    // 只有一个可用类别时直接带出该类别的方法，减少一次点击。
    if (draft.categories.length === 1) await chooseCategory(row, draft.categories[0]!.id)
  } catch (error) {
    if (alive && sequence === sampleSequence && !sampling.loadFailed) {
      sampling.loadFailed = true
      sampling.error = errorMessage(error, '加载取样配置失败。')
      if (isAxiosError(error) && error.response?.status === 409) void load()
    }
  } finally { if (alive && sequence === sampleSequence) sampling.loading = false }
}
async function loadSamplingDraft(id: number, categoryId: number | null, sequence: number): Promise<SampleDraft | undefined> {
  const query = categoryId == null ? '' : `?category_id=${categoryId}`
  const draft = unwrap<SampleDraft>(await request.get<unknown, unknown>(`${samplingUrl(id)}${query}`))
  if (!alive || sequence !== sampleSequence) return undefined
  if (!Array.isArray(draft?.methods) || !Array.isArray(draft?.categories) || !Number.isSafeInteger(draft.received_qty) || draft.received_qty < 1) {
    throw new Error('取样配置格式无效')
  }
  sampling.quantity = draft.received_qty
  sampling.fingerprint = draft.fingerprint
  sampling.categoryId = draft.category_id ?? null
  sampling.methods = draft.methods
  sampling.counts = {}
  sampling.methodErrors = {}
  for (const method of draft.methods) sampling.counts[method.id] = method.suggested_count == null ? '' : String(method.suggested_count)
  return draft
}
/** 选定检验类别后重新拉取该类别下的检验方法与建议数量。 */
async function chooseCategory(row: Arrival, categoryId: number | null) {
  if (submitting.value) return
  const sequence = ++sampleSequence
  sampling.categoryId = categoryId
  sampling.methodsLoading = true
  sampling.error = ''
  sampling.loadFailed = false
  try {
    await loadSamplingDraft(row.id, categoryId, sequence)
  } catch (error) {
    if (alive && sequence === sampleSequence) {
      sampling.methods = []
      sampling.error = errorMessage(error, '加载该检验类别的检验方法失败。')
    }
  } finally { if (alive && sequence === sampleSequence) sampling.methodsLoading = false }
}
function setCount(id: number, value: string) { sampling.counts[id] = value; delete sampling.methodErrors[id]; sampling.error = '' }
function integer(text: string): number | undefined {
  const value = text.trim()
  if (!/^\d+$/.test(value)) return undefined
  const number = Number(value)
  return Number.isSafeInteger(number) ? number : undefined
}
function samplingPayload() {
  sampling.methodErrors = {}
  sampling.error = ''
  const quantity = sampling.quantity
  if (!quantity || !sampling.methods.length) return
  const methods = sampling.methods.flatMap((method) => {
    const count = integer(sampling.counts[method.id] ?? '')
    const min = isRequired(method) ? 1 : 0
    if (count === undefined || count < min || count > quantity) {
      sampling.methodErrors[method.id] = `请输入 ${min}–${quantity} 之间的整数。`
      return []
    }
    if (count > 0 && method.sections.some((section) => !section.item_names?.length)) {
      sampling.methodErrors[method.id] = '此方法含未启用点检项目的类别，请先补齐配置。'
      return []
    }
    return [{ id: method.id, sample_count: count }]
  })
  if (Object.keys(sampling.methodErrors).length) { sampling.error = '请检查各方法的取样数量。'; return }
  if (!methods.some((method) => method.sample_count > 0)) { sampling.error = '请至少选择一种方法，并填写大于 0 的取样数量。'; return }
  return { methods, fingerprint: sampling.fingerprint, ...(sampling.categoryId == null ? {} : { category_id: sampling.categoryId }) }
}
async function submitSampling(row: Arrival) {
  if (submitting.value || sampling.loading || row.id !== sampling.rowId || sampled(row)) return
  const payload = samplingPayload()
  if (!payload) return
  submitting.value = true
  try {
    const inspection = unwrap<Inspection>(await request.post<unknown, unknown>(samplingUrl(row.id), payload))
    if (!alive) return
    if (!Number.isSafeInteger(inspection?.id)) throw new Error('检验单编号未返回')
    recentInspection.value = inspection
    const current = rows.value.find((item) => item.id === row.id)
    if (current) { current.inspection_id = inspection.id; current.inspection_number = inspection.number; current.status = 'SAMPLED' }
    closeSampling()
    await load()
  } catch (error) {
    if (alive && row.id === sampling.rowId) {
      sampling.error = errorMessage(error, '取样提交失败。若网络异常，请刷新列表核对是否已生成检验单。')
      if ((isAxiosError(error) && error.response?.status === 409) || sampling.error.includes('已取样')) void load()
    }
  } finally { if (alive) submitting.value = false }
}

function newArrival() {
  return { po_number: '', project_name: '', material: null as number | null, supplier_code: '', supplier_name: '',
    expected_date: null as string | null, received_qty: '', received_at: null as Date | null, lot_no: '' }
}
const form = reactive(newArrival())
const editorVisible = ref(false)
const saving = ref(false)
const editorError = ref('')
const fieldErrors = reactive<Record<string, string>>({})
const materialLookup = reactive({ options: [] as MaterialOption[], selected: null as MaterialOption | null, term: '', loading: false, error: '' })
type SupplierOption = Pick<MaterialOption, 'id' | 'code' | 'name'>
const emptySupplierLookup = () => ({ options: [] as SupplierOption[], selected: null as SupplierOption | null, term: '', loading: false, error: '' })
const supplierLookup = reactive(emptySupplierLookup())
let supplierSequence = 0
const supplierOptions = computed(() => {
  const selected = supplierLookup.selected
  return selected && !supplierLookup.options.some((option) => option.code === selected.code) ? [selected, ...supplierLookup.options] : supplierLookup.options
})
let materialSequence = 0
const materialOptions = computed(() => {
  const selected = materialLookup.selected
  return selected && !materialLookup.options.some((option) => option.id === selected.id) ? [selected, ...materialLookup.options] : materialLookup.options
})
function materialLabel(option: MaterialOption) { return [option.code, option.name].filter(Boolean).join(' / ') }
function clearFieldError(key: string) { delete fieldErrors[key]; if (!Object.keys(fieldErrors).length) editorError.value = '' }
function clearFieldErrors() { Object.keys(fieldErrors).forEach((key) => delete fieldErrors[key]) }
function openArrivalEditor() {
  if (saving.value || submitting.value) return
  materialSequence++
  supplierSequence++
  Object.assign(supplierLookup, emptySupplierLookup())
  Object.assign(form, newArrival())
  Object.assign(materialLookup, { options: [], selected: null, term: '', loading: false, error: '' })
  clearFieldErrors()
  editorError.value = ''
  editorVisible.value = true
}
function chooseMaterial(value: unknown) {
  form.material = typeof value === 'number' ? value : null
  materialLookup.selected = materialLookup.options.find((option) => option.id === form.material) ?? null
  clearFieldError('material')
}
async function lookupMaterials(term: string) {
  if (!editorVisible.value) return
  const sequence = ++materialSequence
  materialLookup.term = term.trim()
  materialLookup.loading = true
  materialLookup.error = ''
  try {
    const list = await getPage<MaterialOption>('/md/materials/', { page: 1, pageSize: 40, status: 'ENABLED', search: materialLookup.term || undefined })
    if (!alive || sequence !== materialSequence || !editorVisible.value) return
    materialLookup.options = list.records.filter((item) => item.status === 'ENABLED')
  } catch (error) {
    if (alive && sequence === materialSequence && editorVisible.value) {
      materialLookup.options = []
      materialLookup.error = errorMessage(error, '加载物料失败。')
    }
  } finally { if (alive && sequence === materialSequence) materialLookup.loading = false }
}
function openSupplierOptions(visible: boolean) {
  if (visible) void lookupSuppliers('')
}
function chooseSupplier(value: unknown) {
  const selected = supplierOptions.value.find((option) => option.code === value) ?? null
  supplierLookup.selected = selected
  form.supplier_code = selected?.code ?? ''
  form.supplier_name = selected?.name ?? ''
  clearFieldError('supplier_code')
}
async function lookupSuppliers(term: string) {
  if (!editorVisible.value) return
  const sequence = ++supplierSequence
  supplierLookup.term = term.trim()
  supplierLookup.loading = true
  supplierLookup.error = ''
  try {
    const list = await getPage<SupplierOption>(`${endpoint}supplier-options/`, { page: 1, pageSize: 40, search: supplierLookup.term || undefined })
    if (alive && sequence === supplierSequence && editorVisible.value) supplierLookup.options = list.records
  } catch (error) {
    if (alive && sequence === supplierSequence && editorVisible.value) {
      supplierLookup.options = []
      supplierLookup.error = errorMessage(error, '加载供应商失败。')
    }
  } finally { if (alive && sequence === supplierSequence) supplierLookup.loading = false }
}
function arrivalPayload() {
  if (!form.po_number.trim()) fieldErrors.po_number = '请输入采购单号。'
  if (form.material === null) fieldErrors.material = '请选择启用的产品物料。'
  if (!form.supplier_code) fieldErrors.supplier_code = '请选择启用的供应商。'
  const receivedQty = integer(form.received_qty)
  if (!receivedQty || receivedQty > 2_147_483_647) fieldErrors.received_qty = '请输入 1–2147483647 之间的整数。'
  if (!form.received_at || Number.isNaN(form.received_at.getTime())) fieldErrors.received_at = '请选择实际到货时间。'
  if (Object.keys(fieldErrors).length) return
  return { po_number: form.po_number.trim(), project_name: form.project_name.trim(), material: form.material,
    supplier_code: form.supplier_code, expected_date: form.expected_date || null,
    received_qty: receivedQty, received_at: form.received_at?.toISOString(), lot_no: form.lot_no.trim() }
}
async function saveArrival() {
  if (saving.value || !editorVisible.value) return
  clearFieldErrors()
  editorError.value = ''
  const payload = arrivalPayload()
  if (!payload) { editorError.value = '请检查标注的到货信息。'; return }
  saving.value = true
  try {
    unwrap(await request.post<unknown, unknown>(endpoint, payload))
    if (!alive) return
    editorVisible.value = false
    ElMessage.success('到货记录已登记')
    keyword.value = ''; status.value = ''; search()
  } catch (error) {
    if (!alive) return
    const body = errorBody(error)
    const fields = record(body?.errors) ?? record(body?.data) ?? body
    for (const key of Object.keys(form)) {
      const found = messages(fields?.[key])
      if (found.length) fieldErrors[key] = found.join('；')
    }
    editorError.value = messages(body?.msg ?? body?.detail ?? fields?.non_field_errors).join('；')
      || (Object.keys(fieldErrors).length ? '请修正标注的到货信息。' : errorMessage(error, '登记到货失败。'))
  } finally { if (alive) saving.value = false }
}
onMounted(load)
onBeforeUnmount(() => { alive = false })
</script>

<style scoped>
/* Hallmark · shape: app screen · genre: modern-minimal · theme: QMS MES reference · signature: sampling inside the arrival row · v2.0.0 */
/* Hallmark · pre-emit critique: P3 H4 E4 S5 R5 V3 · weakest: V, preserve the arrival table and give method inputs a separate line within the expanded row. */
.incoming-page, .arrival-editor { --space-1: 4px; --space-2: 8px; --space-3: 12px; --space-4: 16px; --space-5: 20px; min-width: 0; }
.page-heading { padding: var(--space-3) var(--space-5) var(--space-2); }
h1, h2, h3 { margin: 0; min-width: 0; overflow-wrap: break-word; text-wrap: balance; }
h1 { font-size: var(--el-font-size-large); }
h2, h3 { font-size: var(--el-font-size-base); }
.page-heading p { margin: var(--space-1) 0 0; color: var(--el-text-color-secondary); font-size: var(--el-font-size-small); }
.arrival-toolbar { height: auto; min-height: 52px; flex-wrap: wrap; padding: var(--space-2) var(--space-5); }
.toolbar-left, .toolbar-right { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2); }
.toolbar-left :deep(.el-button + .el-button), .toolbar-right :deep(.el-button + .el-button) { margin-left: 0; }
.query-control { width: 245px; }
.status-control { width: 112px; }
.receipt-banner { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-3); padding: var(--space-2) var(--space-5);
  border-bottom: 1px solid var(--el-border-color-light); background: var(--el-color-success-light-9); }
.text-link { color: var(--el-color-primary-dark-2); text-decoration: underline; text-underline-offset: 0.16em; }
.text-link:hover { color: var(--el-color-primary); }
.text-link:active { text-decoration-thickness: 2px; }
.incoming-page :focus-visible, .arrival-editor :focus-visible { outline: 2px solid var(--el-color-primary-dark-2); outline-offset: -2px; }
/* 输入组件外层已有聚焦边框，不再给内部文字输入框重复描边。 */
.arrival-editor :deep(.el-input__inner:focus-visible),
.arrival-editor :deep(.el-select__input:focus-visible) { outline: none; }
.incoming-page :deep(button:disabled), .arrival-editor :deep(button:disabled) { cursor: not-allowed; opacity: 0.55; }
.arrival-table { flex: 1; min-height: 0; min-width: 0; container-type: inline-size; }
.arrival-table :deep(.el-table__expanded-cell) { padding: 0; }
.sample-detail { position: sticky; inset-inline-start: 0; max-width: 100cqw; box-sizing: border-box;
  text-align: left; padding: var(--space-3) var(--space-5); background: var(--el-fill-color-lighter); }
.sample-heading, .method-heading { display: flex; gap: var(--space-2); align-items: center; flex-wrap: wrap; }
.sample-heading { justify-content: space-between; }
.sample-heading span, .sample-hint { color: var(--el-text-color-secondary); font-size: var(--el-font-size-small); }
.sample-hint { margin: var(--space-1) 0; white-space: normal; line-height: 1.45; }
.sample-error { margin: var(--space-2) 0; }
.sample-empty, .table-feedback { padding: var(--space-2) 0; font-size: var(--el-font-size-base); white-space: normal; }
.category-picker { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 10px; }
.methods-grid { margin: var(--space-2) 0; border-top: 1px solid var(--el-border-color-light); }
.method-row { display: grid; grid-template-columns: minmax(0, 1fr) minmax(130px, 180px); gap: var(--space-4);
  padding: var(--space-2) 0; border-bottom: 1px solid var(--el-border-color-light); }
.method-sections { padding-left: var(--space-4); margin: var(--space-1) 0 0; white-space: normal; }
.method-sections li { line-height: 1.5; padding: var(--space-1) 0; }
.method-sections span { margin-right: var(--space-2); }
.method-count label { display: block; margin-bottom: var(--space-1); }
.field-error { color: var(--el-color-danger); }
.sample-actions { display: flex; justify-content: flex-end; }
.arrival-pager { overflow: auto; }
.arrival-editor { max-height: 63dvh; overflow-y: auto; padding: var(--space-1); }
.material-select { width: 100%; }
.field-note { flex-basis: 100%; font-size: var(--el-font-size-small); }
@media (max-width: 700px) {
  .arrival-pager { justify-content: flex-start; }
  .method-row { grid-template-columns: minmax(0, 1fr); gap: var(--space-2); }
  .method-count { max-width: 160px; }
}
</style>
