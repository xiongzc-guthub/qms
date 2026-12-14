<template>
  <div class="qms-page">
    <div class="qms-toolbar">
      <div class="qms-toolbar__left">
        <el-input
          v-model="keyword"
          :aria-label="`搜索${queueLabel}记录`"
          :placeholder="searchPlaceholder"
          style="width: 260px"
          clearable
          @keyup.enter="search"
          @clear="search"
        />
        <el-button type="primary" @click="search">查询</el-button>
        <el-button @click="resetQuery">重置</el-button>
      </div>
    </div>

    <div class="qms-page__body">
      <div class="qms-toolbar">
        <div class="qms-toolbar__right"><TableColumnSettings :settings="columnSettings" /></div>
      </div>
      <el-table
        v-loading="loading"
        :data="rows"
        :row-key="manualRegistration ? 'id' : 'source_row_id'"
        class="qms-table"
        border
        stripe
        height="100%"
      >
        <el-table-column
          v-for="column in visibleColumns"
          :key="column.key"
          :prop="column.key"
          :label="column.label"
          :min-width="column.minWidth"
          :formatter="(row: ExecutionSamplingSource) => cellText(row, column)"
          show-overflow-tooltip
        />
        <el-table-column label="操作" width="92" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openSampling(row)">取样</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div v-if="loadFailed" role="alert">
            {{ pendingLabel }}列表加载失败。<el-button link type="primary" @click="load">重试</el-button>
          </div>
          <span v-else-if="!loading">{{ appliedSearch ? '没有匹配的' : '暂无' }}{{ pendingLabel }}记录</span>
        </template>
      </el-table>
    </div>

    <div class="qms-pager">
      <el-pagination
        :current-page="page"
        :page-size="pageSize"
        :total="total"
        :page-sizes="[20, 30, 50, 100]"
        :disabled="loading || loadFailed"
        layout="total, sizes, prev, pager, next, jumper"
        @update:current-page="changePage"
        @update:page-size="changePageSize"
      />
    </div>

    <el-dialog v-model="samplingVisible" :title="samplingLabel" width="min(960px, calc(100% - 24px))"
      destroy-on-close :close-on-click-modal="false" :close-on-press-escape="!taking" :show-close="!taking">
      <template v-if="samplingSource">
        <el-descriptions :column="2" border size="small">
          <template v-if="isManualRegistrationSource(samplingSource)">
            <el-descriptions-item :label="documentLabel">{{ samplingSource.document_no }}</el-descriptions-item>
            <el-descriptions-item v-if="samplingSource.inspection_type === 'SALES_RETURN'" :label="salesOrderNoLabel">
              {{ samplingSource.sales_order_no }}
            </el-descriptions-item>
            <el-descriptions-item v-if="samplingSource.inspection_type === 'PRODUCTION_RETURN'" :label="shopTaskNoLabel">
              {{ samplingSource.shop_task_no }}
            </el-descriptions-item>
            <el-descriptions-item label="行号">{{ samplingSource.line_no }}</el-descriptions-item>
            <el-descriptions-item label="批号">{{ samplingSource.lot_no }}</el-descriptions-item>
            <el-descriptions-item label="来源">{{ samplingSource.source_label }}</el-descriptions-item>
            <template v-if="samplingSource.inspection_type === 'TRANSFER'">
              <el-descriptions-item label="移出库房">{{ samplingSource.from_warehouse }}</el-descriptions-item>
              <el-descriptions-item label="移入库房">{{ samplingSource.to_warehouse }}</el-descriptions-item>
            </template>
            <el-descriptions-item label="登记产品">{{ label(samplingSource.product_code, samplingSource.product_name) }}</el-descriptions-item>
            <el-descriptions-item label="登记送检量">{{ samplingSource.submitted_quantity }} {{ samplingSource.unit }}</el-descriptions-item>
          </template>
          <template v-else>
            <el-descriptions-item label="任务卡号">{{ samplingSource.task_card_no || '未提供' }}</el-descriptions-item>
            <el-descriptions-item label="车间任务号">{{ samplingSource.shop_task_no || '未提供' }}</el-descriptions-item>
            <el-descriptions-item label="MES 产品">{{ label(samplingSource.product_code, samplingSource.product_name) }}</el-descriptions-item>
            <el-descriptions-item label="MES 工序">{{ label(samplingSource.process_code, samplingSource.process_name) }}</el-descriptions-item>
          </template>
        </el-descriptions>
        <el-divider />
        <el-alert v-if="definitionsError" :title="definitionsError" type="error" :closable="false" show-icon>
          <el-button link type="primary" @click="loadDefinitions">重试</el-button>
        </el-alert>
        <el-form label-position="top" :disabled="taking" @submit.prevent>
          <el-row :gutter="16">
            <el-col :xs="24" :sm="8">
              <el-form-item label="标准范围" required>
                <el-select v-model="scopeMode" placeholder="选择标准范围" @change="changeScopeMode">
                  <el-option label="产品专用" value="product" />
                  <el-option label="通用（不指定产品）" value="common" />
                </el-select>
              </el-form-item>
            </el-col>
            <el-col :xs="24" :sm="8">
              <el-form-item label="QMS 工序" :required="workType === 'process'">
                <el-select v-model="processStepId" :placeholder="workType === 'process' ? '选择 QMS 工序' : '不指定工序'" clearable filterable
                  :loading="definitionsLoading" @change="invalidatePreview">
                  <el-option v-for="item in processOptions" :key="item.id" :label="label(item.code, item.name)" :value="item.id" />
                </el-select>
              </el-form-item>
            </el-col>
            <el-col :xs="24" :sm="8">
              <el-form-item :label="categoryLabel" required>
                <el-select v-model="categoryId" :placeholder="`选择${categoryLabel}`" clearable filterable
                  :loading="definitionsLoading" @change="invalidatePreview">
                  <el-option v-for="item in categoryOptions" :key="item.id" :label="label(item.code, item.name)" :value="item.id" />
                </el-select>
              </el-form-item>
            </el-col>
          </el-row>
          <el-form-item v-if="!manualRegistration && scopeMode === 'product'" label="QMS 产品" required>
            <span v-if="materialLoading" role="status">正在匹配 QMS 产品</span>
            <span v-else-if="matchedMaterial">{{ label(matchedMaterial.code, matchedMaterial.name) }}</span>
            <span v-else role="alert">{{ materialError }}</span>
            <el-button v-if="lookupFailed" link type="primary" @click="lookupMaterial">重试</el-button>
          </el-form-item>
          <el-row :gutter="16">
            <el-col v-if="!manualRegistration" :xs="24" :sm="8">
              <el-form-item label="送检量" required>
                <el-input v-model="submittedQuantity" inputmode="decimal" maxlength="19" />
              </el-form-item>
            </el-col>
            <el-col v-if="!manualRegistration" :xs="24" :sm="8">
              <el-form-item label="单位" required>
                <el-input v-model="unit" maxlength="32" />
              </el-form-item>
            </el-col>
            <el-col :xs="24" :sm="8">
              <el-form-item label="实际取样量（样本数）" required>
                <el-input v-model="sampleCount" inputmode="numeric" maxlength="4" />
              </el-form-item>
            </el-col>
          </el-row>
        </el-form>
        <el-alert v-if="samplingError" :title="samplingError" type="error" :closable="false" show-icon />
        <template v-if="preview">
          <el-divider content-position="left">标准预览（{{ preview.items.length }} 项）</el-divider>
          <el-table :data="preview.items" row-key="id" class="qms-table" border size="small" max-height="260">
            <el-table-column prop="item_name" label="检验项目" min-width="135" />
            <el-table-column prop="standard" label="判定标准" min-width="190" show-overflow-tooltip />
            <el-table-column prop="check_method_name" label="检查方法" min-width="115" />
            <el-table-column prop="tool" label="工具" min-width="95" />
            <el-table-column prop="lower_limit" label="下限" min-width="86" />
            <el-table-column prop="upper_limit" label="上限" min-width="86" />
            <el-table-column prop="unit" label="单位" min-width="72" />
          </el-table>
        </template>
      </template>
      <template #footer>
        <el-button :disabled="taking" @click="samplingVisible = false">取消</el-button>
        <el-button :disabled="!scope || taking" :loading="previewLoading" @click="loadPreview">预览标准</el-button>
        <el-button type="primary" :disabled="!preview || previewLoading" :loading="taking" @click="confirmSampling">确认取样</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  isManualRegistrationSource, isManualRegistrationWorkType, isValidSubmittedQuantity, listLocalProcessDefinitions,
  listPendingProcessSampling, manualDocumentLabel, manualRegistrationSearchPlaceholder, previewProcessStandard, processExecutionError,
  processExecutionErrorCode, processWorkTypeFromMeta, resolveProcessMaterial, salesOrderNoLabel, shopTaskNoLabel,
  takeManualRegistrationSample, takeProcessSample,
  type ExecutionSamplingSource, type ManualRegistrationSource, type ProcessSamplingSource, type ProcessScope, type ProcessStandardPreview,
  type TransferRegistrationInput,
} from '@/api/processExecution'
import TableColumnSettings from '@/components/TableColumnSettings.vue'
import { useTableColumns } from '@/composables/useTableColumns'
import { useUserStore } from '@/stores/user'

// 路由切换时重新挂载页面，以清除取样、筛选和分页状态。
const user = useUserStore()
const workType = processWorkTypeFromMeta(useRoute().meta.workType)
const manualRegistration = isManualRegistrationWorkType(workType)
const documentLabel = manualRegistration ? manualDocumentLabel(workType) : '单据号'
const searchPlaceholder = manualRegistration ? manualRegistrationSearchPlaceholder(workType) : '搜索关键词'
const categoryLabel = {
  'finished-receipt': '完工检验类别', shipment: '发货检验类别', transfer: '移库检验类别', 'sales-return': '销售退货检验类别',
  'production-return': '生产退料检验类别', 'last-piece': '检验类别', process: '检验类别',
}[workType]
const queueLabel = {
  'finished-receipt': '完工检待取样', shipment: '发货检待取样', transfer: '移库检待取样', 'sales-return': '销售退货检待取样',
  'production-return': '生产退料检待取样', 'last-piece': '末件检待取样', process: '过程检待取样',
}[workType]
const pendingLabel = workType === 'process' ? '待取样' : queueLabel
const samplingLabel = {
  'finished-receipt': '完工入库取样', shipment: '发货检取样', transfer: '移库检取样', 'sales-return': '销售退货检取样',
  'production-return': '生产退料检取样', 'last-piece': '末件检取样', process: '过程检取样',
}[workType]

function localColumn(key: keyof ManualRegistrationSource, label: string, minWidth: number) {
  return { key, label, minWidth, value: (row: ExecutionSamplingSource) => isManualRegistrationSource(row) ? row[key] : '' }
}

function warehouseColumn(key: Exclude<keyof TransferRegistrationInput, keyof ManualRegistrationSource>, label: string) {
  return { key, label, minWidth: 130, value: (row: ExecutionSamplingSource) =>
    isManualRegistrationSource(row) && row.inspection_type === 'TRANSFER' ? row[key] : '' }
}

function mesColumn(key: keyof ProcessSamplingSource, label: string, minWidth: number) {
  return { key, label, minWidth, value: (row: ExecutionSamplingSource) => !isManualRegistrationSource(row) ? row[key] : '' }
}

function productColumn(key: 'product_code' | 'product_name' | 'product_spec', label: string, minWidth: number) {
  return { key, label, minWidth, value: (row: ExecutionSamplingSource) => row[key] }
}

const productColumns = [
  productColumn('product_code', '产品编码', 140),
  productColumn('product_name', '产品名称', 160),
  productColumn('product_spec', '产品规格', 150),
]
const columns = manualRegistration ? [
  localColumn('document_no', documentLabel, 150),
  ...(workType === 'sales-return' ? [{
    key: 'sales_order_no', label: salesOrderNoLabel, minWidth: 150,
    value: (row: ExecutionSamplingSource) => isManualRegistrationSource(row) && row.inspection_type === 'SALES_RETURN' ? row.sales_order_no : '',
  }] : []),
  ...(workType === 'production-return' ? [{
    key: 'shop_task_no', label: shopTaskNoLabel, minWidth: 150,
    value: (row: ExecutionSamplingSource) => isManualRegistrationSource(row) && row.inspection_type === 'PRODUCTION_RETURN' ? row.shop_task_no : '',
  }] : []),
  localColumn('line_no', '行号', 82),
  localColumn('lot_no', '批号', 138),
  ...(workType === 'transfer' ? [warehouseColumn('from_warehouse', '移出库房'), warehouseColumn('to_warehouse', '移入库房')] : []),
  ...productColumns,
  localColumn('submitted_quantity', '登记送检量', 115),
  localColumn('unit', '单位', 80),
  localColumn('source_label', '来源', 120),
] : [
  mesColumn('source_row_id', '来源行 ID', 120),
  mesColumn('task_card_no', '任务卡号', 150),
  mesColumn('shop_task_no', '车间任务号', 150),
  ...productColumns,
  mesColumn('process_code', '工序编码', 120),
  mesColumn('process_name', '工序名称', 140),
  mesColumn('source_created_at', '来源创建时间', 190),
]

const columnSettings = useTableColumns({
  accountKey: () => user.user?.id, pageKey: 'qc-process-sampling',
  columns: columns as ConfiguredColumn[],
})
const visibleColumns = columnSettings.visibleColumns
type ConfiguredColumn = { key: string; label: string; minWidth: number; value?: (row: ExecutionSamplingSource) => unknown }
function cellText(row: ExecutionSamplingSource, column: ConfiguredColumn): string {
  const value = column.value ? column.value(row) : undefined
  return value === null || value === undefined || value === '' ? '—' : String(value)
}
const keyword = ref('')
const appliedSearch = ref('')
const rows = ref<ExecutionSamplingSource[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(true)
const loadFailed = ref(false)
let requestId = 0

async function load() {
  // 快速连续查询时，仅最后一次请求可以更新列表。
  const id = ++requestId
  loading.value = true
  loadFailed.value = false
  try {
    const { data } = await listPendingProcessSampling(workType, {
      search: appliedSearch.value,
      page: page.value,
      pageSize: pageSize.value,
    })
    if (id !== requestId) return
    rows.value = data.records
    total.value = data.total
  } catch {
    if (id !== requestId) return
    rows.value = []
    loadFailed.value = true
  } finally {
    if (id === requestId) loading.value = false
  }
}

function search() {
  appliedSearch.value = keyword.value.trim()
  page.value = 1
  void load()
}

function resetQuery() {
  keyword.value = ''
  search()
}

function changePage(value: number) {
  if (value === page.value) return
  page.value = value
  void load()
}

function changePageSize(value: number) {
  if (value === pageSize.value) return
  pageSize.value = value
  page.value = 1
  void load()
}

const samplingVisible = ref(false)
const samplingSource = ref<ExecutionSamplingSource | null>(null)
const processOptions = ref<Awaited<ReturnType<typeof listLocalProcessDefinitions>>>([])
const categoryOptions = ref<Awaited<ReturnType<typeof listLocalProcessDefinitions>>>([])
const definitionsError = ref('')
const definitionsLoading = ref(false)
const scopeMode = ref<'product' | 'common'>()
const processStepId = ref<number>()
const categoryId = ref<number>()
const matchedMaterial = ref<Awaited<ReturnType<typeof resolveProcessMaterial>>>(null)
const materialLoading = ref(false)
const materialError = ref('')
const lookupFailed = ref(false)
const submittedQuantity = ref('')
const unit = ref('')
const sampleCount = ref('')
const preview = ref<ProcessStandardPreview | null>(null)
const previewLoading = ref(false)
const taking = ref(false)
const samplingError = ref('')
let previewRequest = 0
let materialRequest = 0

const scope = computed<ProcessScope | null>(() => {
  if ((workType === 'process' && !processStepId.value) || !categoryId.value || !scopeMode.value) return null
  const source = samplingSource.value
  const materialId = manualRegistration
    ? (source && isManualRegistrationSource(source) ? source.material_id : undefined)
    : matchedMaterial.value?.id
  if (scopeMode.value === 'product' && !materialId) return null
  return {
    material_id: scopeMode.value === 'common' ? null : materialId!,
    process_step_id: processStepId.value || null,
    inspection_category_id: categoryId.value,
  }
})

function label(code: string, name: string) {
  return [code, name].filter(Boolean).join(' / ') || '未提供'
}

async function loadDefinitions() {
  if (definitionsLoading.value) return
  definitionsLoading.value = true
  definitionsError.value = ''
  try {
    const [processes, categories] = await Promise.all([
      listLocalProcessDefinitions(workType, 'processes'), listLocalProcessDefinitions(workType, 'categories'),
    ])
    processOptions.value = processes
    categoryOptions.value = categories
  } catch (error) {
    definitionsError.value = processExecutionError(error, '无法加载 QMS 工序或检验类别。')
  } finally {
    definitionsLoading.value = false
  }
}

function openSampling(row: ExecutionSamplingSource) {
  if (taking.value) return
  samplingSource.value = row
  scopeMode.value = manualRegistration ? 'product' : undefined
  processStepId.value = undefined
  categoryId.value = undefined
  submittedQuantity.value = ''
  unit.value = ''
  sampleCount.value = ''
  changeScopeMode()
  samplingVisible.value = true
  void loadDefinitions()
}

function invalidatePreview() {
  previewRequest++
  preview.value = null
  previewLoading.value = false
  samplingError.value = ''
}

function changeScopeMode() {
  invalidatePreview()
  materialRequest++
  matchedMaterial.value = null
  lookupFailed.value = false
  materialLoading.value = false
  materialError.value = ''
  if (!manualRegistration && scopeMode.value === 'product') void lookupMaterial()
}

async function lookupMaterial() {
  if (manualRegistration || !samplingSource.value || scopeMode.value !== 'product') return
  invalidatePreview()
  const request = ++materialRequest
  const productCode = samplingSource.value.product_code
  lookupFailed.value = false
  materialError.value = ''
  if (!productCode) {
    materialError.value = '缺少 MES 产品编码，无法匹配产品专用标准。'
    return
  }
  materialLoading.value = true
  try {
    const material = await resolveProcessMaterial(productCode)
    if (request !== materialRequest) return
    matchedMaterial.value = material
    if (!material) materialError.value = `QMS 没有启用且编码等于 ${productCode} 的物料。`
  } catch (error) {
    if (request !== materialRequest) return
    lookupFailed.value = true
    materialError.value = processExecutionError(error, '无法查询 QMS 产品。')
  } finally {
    if (request === materialRequest) materialLoading.value = false
  }
}

async function loadPreview() {
  const currentScope = scope.value
  const source = samplingSource.value
  if (!currentScope || !source || taking.value) return
  invalidatePreview()
  const request = previewRequest
  previewLoading.value = true
  try {
    const snapshot = await previewProcessStandard(workType, source.id, currentScope)
    if (request === previewRequest) preview.value = snapshot
  } catch (error) {
    if (request === previewRequest) samplingError.value = processExecutionError(error, '标准预览失败。')
  } finally {
    if (request === previewRequest) previewLoading.value = false
  }
}

async function confirmSampling() {
  const source = samplingSource.value
  const snapshot = preview.value
  const countText = sampleCount.value.trim()
  const count = Number(countText)
  if (!source || !snapshot || taking.value || previewLoading.value) return
  samplingError.value = ''
  const registeredSource = isManualRegistrationSource(source) ? source : null
  if (manualRegistration && !registeredSource) {
    samplingError.value = {
      'finished-receipt': '无有效的完工入库登记来源。', shipment: '无有效的发货送检登记来源。', transfer: '无有效的移库送检登记来源。',
      'sales-return': '无有效的销售退货送检登记来源。', 'production-return': '无有效的生产退料送检登记来源。',
    }[workType]
    return
  }
  const amount = registeredSource?.submitted_quantity ?? submittedQuantity.value.trim()
  const enteredUnit = registeredSource?.unit ?? unit.value.trim()
  if (!manualRegistration && !isValidSubmittedQuantity(amount)) {
    samplingError.value = '送检量须为正数，最多 12 位整数和 6 位小数。'
  } else if (!manualRegistration && !enteredUnit) {
    samplingError.value = '单位不能为空。'
  } else if (!/^\d+$/.test(countText) || count < 1 || count > 1000) {
    samplingError.value = '实际取样量须为 1 至 1000 的整数。'
  } else if (count > Number(amount)) {
    samplingError.value = '实际取样量不能超过送检量。'
  } else {
    taking.value = true
    try {
      const input = { scope: snapshot.scope, fingerprint: snapshot.fingerprint, sample_count: count }
      const inspection = manualRegistration
        ? await takeManualRegistrationSample(workType, source.id, input)
        : await takeProcessSample(workType, source.id, { ...input, submitted_quantity: amount, unit: enteredUnit })
      ElMessage.success(`取样成功，检验单号 ${inspection.id}`)
      samplingVisible.value = false
      if (rows.value.length === 1 && page.value > 1) page.value--
      void load()
    } catch (error) {
      const code = processExecutionErrorCode(error)
      if (code === 'stale_fingerprint' || code === 'source_already_taken') invalidatePreview()
      if (code === 'source_already_taken') {
        if (rows.value.length === 1 && page.value > 1) page.value--
        void load()
      }
      samplingError.value = processExecutionError(error, '确认取样失败。')
    } finally {
      taking.value = false
    }
  }
}

onMounted(load)
</script>
