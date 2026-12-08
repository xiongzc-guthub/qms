<template>
  <div class="qms-page">
    <div class="qms-toolbar">
      <div class="qms-toolbar__left">
        <el-input v-model="keyword" :aria-label="`搜索${inspectionLabel}单`"
          :placeholder="searchPlaceholder"
          style="width: 240px" clearable @keyup.enter="search" @clear="search" />
        <el-select v-model="status" aria-label="检验单状态" placeholder="全部状态" style="width: 120px"
          clearable @change="search">
          <el-option label="待检验" value="OPEN" />
          <el-option label="已完结" value="COMPLETED" />
        </el-select>
        <el-button type="primary" @click="search">查询</el-button>
        <el-button @click="resetQuery">重置</el-button>
      </div>
    </div>

    <div class="qms-page__body">
      <el-table v-loading="loading" :data="rows" row-key="id" class="qms-table" border stripe height="100%">
        <el-table-column prop="id" label="检验单号" min-width="105" />
        <template v-if="manualRegistration">
          <el-table-column prop="source.document_no" :label="documentLabel" min-width="140" show-overflow-tooltip />
          <el-table-column v-if="workType === 'sales-return'" prop="source.sales_order_no" :label="salesOrderNoLabel" min-width="150" show-overflow-tooltip />
          <el-table-column v-if="workType === 'production-return'" prop="source.shop_task_no" :label="shopTaskNoLabel" min-width="150" show-overflow-tooltip />
          <el-table-column prop="source.line_no" label="行号" min-width="82" show-overflow-tooltip />
          <el-table-column prop="source.lot_no" label="批号" min-width="138" show-overflow-tooltip />
          <template v-if="workType === 'transfer'">
            <el-table-column prop="source.from_warehouse" label="移出库房" min-width="130" show-overflow-tooltip />
            <el-table-column prop="source.to_warehouse" label="移入库房" min-width="130" show-overflow-tooltip />
          </template>
        </template>
        <template v-else>
          <el-table-column prop="source.task_card_no" label="任务卡号" min-width="140" show-overflow-tooltip />
          <el-table-column prop="source.shop_task_no" label="车间任务号" min-width="140" show-overflow-tooltip />
        </template>
        <el-table-column prop="source.product_code" label="产品编码" min-width="138" show-overflow-tooltip />
        <el-table-column prop="source.product_name" label="产品名称" min-width="160" show-overflow-tooltip />
        <el-table-column :label="manualRegistration ? '登记送检量' : '送检量'" min-width="105">
          <template #default="{ row }">{{ row.submitted_quantity }} {{ row.unit }}</template>
        </el-table-column>
        <el-table-column prop="sample_count" label="样本数" min-width="85" />
        <el-table-column label="状态" min-width="90">
          <template #default="{ row }">
            <el-tag :type="row.status === 'COMPLETED' ? 'info' : 'warning'" size="small">{{ statusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column :label="judgementLabel" min-width="100">
          <template #default="{ row }">
            <el-tag v-if="row.judgement" :type="row.judgement === 'NG' ? 'danger' : 'success'" size="small">{{ row.judgement }}</el-tag>
            <span v-else>未判定</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="88" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openInspection(row.id)">{{ row.status === 'COMPLETED' ? '查看' : '录入' }}</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div v-if="listError" role="alert">{{ listError }} <el-button link type="primary" @click="loadList">重试</el-button></div>
          <span v-else-if="!loading">{{ appliedSearch || status ? '没有匹配的' : '暂无' }}{{ inspectionLabel }}单</span>
        </template>
      </el-table>
    </div>

    <div class="qms-pager">
      <el-pagination :current-page="page" :page-size="pageSize" :total="total" :page-sizes="[20, 30, 50, 100]"
        :disabled="loading || Boolean(listError)" layout="total, sizes, prev, pager, next, jumper"
        @update:current-page="changePage" @update:page-size="changePageSize" />
    </div>

    <el-dialog v-model="visible" :title="`${inspectionLabel}单 ${orderId ?? ''}`" width="min(1120px, calc(100% - 24px))"
      destroy-on-close :close-on-click-modal="false" :close-on-press-escape="!busy" :show-close="!busy" :before-close="closeInspection">
      <el-skeleton v-if="detailLoading" :rows="5" animated />
      <el-alert v-else-if="!detail && detailError" :title="detailError" type="error" :closable="false" show-icon>
        <el-button link type="primary" @click="loadDetail()">重试</el-button>
      </el-alert>
      <template v-else-if="detail">
        <el-descriptions :column="2" border size="small">
          <template v-if="isManualRegistrationSource(detail.source)">
            <el-descriptions-item :label="documentLabel">{{ detail.source.document_no }}</el-descriptions-item>
            <el-descriptions-item v-if="detail.source.inspection_type === 'SALES_RETURN'" :label="salesOrderNoLabel">
              {{ detail.source.sales_order_no }}
            </el-descriptions-item>
            <el-descriptions-item v-if="detail.source.inspection_type === 'PRODUCTION_RETURN'" :label="shopTaskNoLabel">
              {{ detail.source.shop_task_no }}
            </el-descriptions-item>
            <el-descriptions-item label="行号">{{ detail.source.line_no }}</el-descriptions-item>
            <el-descriptions-item label="批号">{{ detail.source.lot_no }}</el-descriptions-item>
            <el-descriptions-item label="来源">{{ detail.source.source_label }}</el-descriptions-item>
            <template v-if="detail.source.inspection_type === 'TRANSFER'">
              <el-descriptions-item label="移出库房">{{ detail.source.from_warehouse }}</el-descriptions-item>
              <el-descriptions-item label="移入库房">{{ detail.source.to_warehouse }}</el-descriptions-item>
            </template>
            <el-descriptions-item label="登记产品">{{ label(detail.source.product_code, detail.source.product_name) }}</el-descriptions-item>
          </template>
          <template v-else>
            <el-descriptions-item label="任务卡号">{{ detail.source.task_card_no || '未提供' }}</el-descriptions-item>
            <el-descriptions-item label="MES 产品">{{ label(detail.source.product_code, detail.source.product_name) }}</el-descriptions-item>
            <el-descriptions-item label="MES 工序">{{ label(detail.source.process_code, detail.source.process_name) }}</el-descriptions-item>
          </template>
          <el-descriptions-item :label="manualRegistration ? '登记送检量' : '送检量'">{{ detail.submitted_quantity }} {{ detail.unit }}</el-descriptions-item>
          <el-descriptions-item label="已录样本">{{ recordedCount }} / {{ detail.sample_count }}</el-descriptions-item>
          <el-descriptions-item label="标准范围">{{ detail.standard_snapshot.scope.material_id === null ? '通用' : '产品专用' }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            {{ statusLabel(detail.status) }}
            <el-tag v-if="displayJudgement" :type="displayJudgement === 'NG' ? 'danger' : 'success'" size="small">
              {{ readOnly || workType === 'sales-return' || workType === 'production-return' ? judgementLabel : '当前汇总' }} {{ displayJudgement }}
            </el-tag>
          </el-descriptions-item>
        </el-descriptions>

        <el-divider content-position="left">样本明细</el-divider>
        <el-form label-position="top" @submit.prevent>
          <el-form-item label="样本">
            <el-select :model-value="sampleNumber" :disabled="busy" filterable @change="switchSample">
              <el-option v-for="sample in detail.samples" :key="sample.number" :value="sample.number"
                :label="`样本 ${sample.number}（${sample.judgement || '未录入'}）`" />
            </el-select>
          </el-form-item>
        </el-form>

        <el-table v-if="activeSample" :data="items" row-key="id" class="qms-table" border size="small" max-height="350">
          <el-table-column prop="item_name" label="检验项目" min-width="135" />
          <el-table-column prop="standard" label="判定标准" min-width="170" show-overflow-tooltip />
          <el-table-column prop="check_method_name" label="检查方法" min-width="110" show-overflow-tooltip />
          <el-table-column prop="tool" label="工具" min-width="85" show-overflow-tooltip />
          <el-table-column label="上下限" min-width="115">
            <template #default="{ row }">{{ row.lower_limit ?? '未提供' }} / {{ row.upper_limit ?? '未提供' }}</template>
          </el-table-column>
          <el-table-column prop="unit" label="单位" min-width="70" />
          <el-table-column label="实测值" min-width="140">
            <template #default="{ row }">
              <template v-if="readOnly">{{ activeSample.results[String(row.id)]?.value || '未提供' }}</template>
              <el-input v-else-if="draft[String(row.id)]" v-model="draft[String(row.id)]!.value" :aria-label="`${row.item_name}实测值`"
                :inputmode="row.value_type === 'NUMERIC' ? 'decimal' : 'text'" :disabled="busy" maxlength="500" />
            </template>
          </el-table-column>
          <el-table-column label="判定" min-width="100">
            <template #default="{ row }">
              <template v-if="readOnly">
                <el-tag v-if="activeSample.results[String(row.id)]?.result"
                  :type="activeSample.results[String(row.id)]?.result === 'NG' ? 'danger' : 'success'" size="small">
                  {{ activeSample.results[String(row.id)]?.result }}
                </el-tag>
                <span v-else>未判定</span>
              </template>
              <el-select v-else-if="draft[String(row.id)]" v-model="draft[String(row.id)]!.result" :aria-label="`${row.item_name}判定`"
                placeholder="未选择" :disabled="busy">
                <el-option label="OK" value="OK" />
                <el-option label="NG" value="NG" />
              </el-select>
            </template>
          </el-table-column>
        </el-table>
        <el-empty v-else description="没有可查看的样本" />

        <el-form v-if="!readOnly && activeSample?.judgement && dirty" label-position="top" @submit.prevent>
          <el-form-item label="改录原因" required>
            <el-input v-model="reason" type="textarea" :rows="2" :disabled="busy" maxlength="300" show-word-limit />
          </el-form-item>
        </el-form>
        <el-alert v-if="detailError" :title="detailError" type="error" :closable="false" show-icon />
      </template>
      <template #footer>
        <el-button :disabled="busy" @click="closeInspection(() => { visible = false })">关闭</el-button>
        <template v-if="detail && !readOnly">
          <el-button :disabled="!dirty || !activeSample || completing" :loading="saving" @click="saveSample">保存样本</el-button>
          <el-button type="primary" :disabled="!canComplete || saving" :loading="completing" @click="completeInspection">完结检验</el-button>
        </template>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  completeProcessInspection, getProcessInspection, isManualRegistrationSource, isManualRegistrationWorkType,
  listProcessInspections, manualDocumentLabel, manualRegistrationSearchPlaceholder, processExecutionError, processExecutionErrorCode,
  processWorkTypeFromMeta, recordProcessSample, salesOrderNoLabel, shopTaskNoLabel,
  type ProcessInspection, type ProcessInspectionRow, type ProcessInspectionSample, type ProcessPointResult,
} from '@/api/processExecution'

// 路由切换时重新挂载页面，以清除录入草稿、筛选和分页状态。
const workType = processWorkTypeFromMeta(useRoute().meta.workType)
const manualRegistration = isManualRegistrationWorkType(workType)
const documentLabel = manualRegistration ? manualDocumentLabel(workType) : '单据号'
const searchPlaceholder = manualRegistration ? manualRegistrationSearchPlaceholder(workType) : '任务卡号 / 产品编码 / 名称'
const inspectionLabel = {
  'finished-receipt': '完工质量检验', shipment: '发货质量检验', transfer: '移库质量检验', 'sales-return': '销售退货质量检验',
  'production-return': '生产退料质量检验', 'last-piece': '末件质量检验', process: '过程检验',
}[workType]
const judgementLabel = workType === 'shipment' || workType === 'transfer' || workType === 'sales-return' || workType === 'production-return' ? '明细判定' : '整单判定'

const keyword = ref('')
const appliedSearch = ref('')
const status = ref<ProcessInspectionRow['status']>()
const rows = ref<ProcessInspectionRow[]>([])
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const loading = ref(false)
const listError = ref('')
let listRequest = 0

async function loadList() {
  const request = ++listRequest
  loading.value = true
  listError.value = ''
  try {
    const { data } = await listProcessInspections(workType, {
      search: appliedSearch.value, status: status.value || undefined, page: page.value, pageSize: pageSize.value,
    })
    if (request !== listRequest) return
    rows.value = data.records
    total.value = data.total
  } catch (error) {
    if (request !== listRequest) return
    rows.value = []
    total.value = 0
    listError.value = processExecutionError(error, `${inspectionLabel}单列表加载失败。`)
  } finally {
    if (request === listRequest) loading.value = false
  }
}

function search() {
  appliedSearch.value = keyword.value.trim()
  page.value = 1
  void loadList()
}

function resetQuery() {
  keyword.value = ''
  status.value = undefined
  search()
}

function changePage(value: number) {
  if (value === page.value) return
  page.value = value
  void loadList()
}

function changePageSize(value: number) {
  if (value === pageSize.value) return
  pageSize.value = value
  page.value = 1
  void loadList()
}

function label(code: string, name: string) {
  return [code, name].filter(Boolean).join(' / ') || '未提供'
}

function statusLabel(value: ProcessInspectionRow['status']) {
  return value === 'COMPLETED' ? '已完结' : '待检验'
}

const visible = ref(false)
const orderId = ref<number>()
const detail = ref<ProcessInspection | null>(null)
const detailLoading = ref(false)
const detailError = ref('')
const saving = ref(false)
const completing = ref(false)
const busy = computed(() => saving.value || completing.value)
const sampleNumber = ref<number>()
const draft = ref<ProcessInspectionSample['results']>({})
const reason = ref('')
let detailRequest = 0

const readOnly = computed(() => detail.value?.status === 'COMPLETED')
const items = computed(() => detail.value?.standard_snapshot.items ?? [])
const samples = computed(() => detail.value?.samples ?? [])
const activeSample = computed(() => samples.value.find(sample => sample.number === sampleNumber.value))
const recordedCount = computed(() => samples.value.filter(sample => sample.judgement).length)
const displayJudgement = computed<ProcessPointResult | ''>(() => {
  if (!detail.value) return ''
  if (readOnly.value) return detail.value.judgement
  if (samples.value.some(sample => sample.judgement === 'NG')) return 'NG'
  return recordedCount.value === detail.value.sample_count && recordedCount.value > 0 ? 'OK' : ''
})
const dirty = computed(() => !readOnly.value && Boolean(activeSample.value) && items.value.some(item => {
  const key = String(item.id)
  const local = draft.value[key]
  const saved = activeSample.value?.results[key]
  return (local?.value.trim() ?? '') !== (saved?.value ?? '') || (local?.result ?? '') !== (saved?.result ?? '')
}))
const canComplete = computed(() => !!detail.value && !readOnly.value && !dirty.value
  && detail.value.sample_count > 0 && recordedCount.value === detail.value.sample_count)

function setSample(number?: number) {
  sampleNumber.value = number
  draft.value = Object.fromEntries(items.value.map(item => {
    const saved = activeSample.value?.results[String(item.id)]
    return [String(item.id), { value: saved?.value ?? '', result: saved?.result ?? '' }]
  }))
  reason.value = ''
  detailError.value = ''
}

async function openInspection(id: number) {
  orderId.value = id
  detail.value = null
  setSample()
  visible.value = true
  await loadDetail()
}

async function loadDetail(preferredSample?: number, conflictMessage = '') {
  const id = orderId.value
  if (id === undefined) return
  const request = ++detailRequest
  detailLoading.value = true
  detailError.value = ''
  try {
    const response = await getProcessInspection(workType, id)
    if (request !== detailRequest || !visible.value) return
    detail.value = response
    setSample(response.samples.find(sample => sample.number === preferredSample)?.number
      ?? response.samples.find(sample => !sample.judgement)?.number ?? response.samples[0]?.number)
    detailError.value = conflictMessage
  } catch (error) {
    if (request === detailRequest) detailError.value = processExecutionError(error, '检验单详情加载失败。')
  } finally {
    if (request === detailRequest) detailLoading.value = false
  }
}

async function confirmDiscard() {
  if (!dirty.value) return true
  try {
    await ElMessageBox.confirm('当前样本有未保存的修改。确定放弃吗？', '未保存的样本', {
      type: 'warning', confirmButtonText: '放弃修改', cancelButtonText: '继续录入',
    })
    return true
  } catch {
    return false
  }
}

async function switchSample(number: number) {
  if (number === sampleNumber.value || busy.value) return
  if (await confirmDiscard()) setSample(number)
}

async function closeInspection(done: () => void) {
  if (busy.value || !(await confirmDiscard())) return
  detailRequest++
  done()
}

async function saveSample() {
  const order = detail.value
  const sample = activeSample.value
  if (!order || !sample || busy.value || readOnly.value || !dirty.value) return
  detailError.value = ''
  const results: Record<string, { value: string; result: ProcessPointResult }> = {}
  for (const item of items.value) {
    const point = draft.value[String(item.id)]
    const value = point?.value.trim() ?? ''
    if (!value || (point?.result !== 'OK' && point?.result !== 'NG')) {
      detailError.value = `“${item.item_name}”的实测值和 OK / NG 判定均为必填。`
      return
    }
    if (item.value_type === 'NUMERIC' && !/^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)$/.test(value)) {
      detailError.value = `“${item.item_name}”的实测值须为有效的十进制数。`
      return
    }
    results[String(item.id)] = { value, result: point.result }
  }
  const changeReason = reason.value.trim()
  if (sample.judgement && !changeReason) {
    detailError.value = '改录原因不能为空。'
    return
  }
  saving.value = true
  try {
    detail.value = await recordProcessSample(workType, order.id, sample.number, sample.revision, results, changeReason)
    setSample(sample.number)
    ElMessage.success(`样本 ${sample.number} 已保存`)
    void loadList()
  } catch (error) {
    const code = processExecutionErrorCode(error)
    if (code === 'stale_sample_revision' || code === 'order_completed') {
      detail.value = null
      setSample()
      await loadDetail(sample.number, code === 'order_completed' ? '本单已被完结，当前仅可查看。' : '该样本已被其他操作更新，已加载最新结果，请核对后重新录入。')
      void loadList()
    } else {
      detailError.value = processExecutionError(error, '保存样本失败。')
    }
  } finally {
    saving.value = false
  }
}

async function completeInspection() {
  const order = detail.value
  if (!order || !canComplete.value || busy.value) return
  completing.value = true
  detailError.value = ''
  try {
    try {
      const completionSubject = workType === 'transfer' ? '该移库明细的检验结果'
        : workType === 'sales-return' ? '该销售退货明细的检验结果'
          : workType === 'production-return' ? '该生产退料明细的检验结果'
            : workType === 'shipment' ? '该发货明细的检验结果' : '本单'
      const completionMessage = `完结后，${completionSubject}不可再录入或修改。`
      await ElMessageBox.confirm(completionMessage, '完结检验', {
        type: 'warning', confirmButtonText: '确认完结', cancelButtonText: '取消',
      })
    } catch {
      return
    }
    detail.value = await completeProcessInspection(workType, order.id)
    setSample(sampleNumber.value)
    ElMessage.success('检验已完结')
    // 按“待检验”查询时，完结可能移除本页的最后一单。
    if (status.value === 'OPEN' && page.value > 1 && rows.value.length === 1) page.value--
    void loadList()
  } catch (error) {
    if (processExecutionErrorCode(error) === 'order_completed') {
      const currentSample = sampleNumber.value
      detail.value = null
      setSample()
      await loadDetail(currentSample, '本单已被完结，当前仅可查看。')
      void loadList()
    } else {
      detailError.value = processExecutionError(error, '完结检验失败。')
    }
  } finally {
    completing.value = false
  }
}

onMounted(loadList)
</script>
