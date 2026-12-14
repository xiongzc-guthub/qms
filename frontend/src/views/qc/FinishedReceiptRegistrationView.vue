<template>
  <div class="qms-page receipt-registration">
    <div class="qms-toolbar">
      <div class="qms-toolbar__left">
        <el-input v-model="keyword" :aria-label="`搜索${registrationLabel}`" :placeholder="manualRegistrationSearchPlaceholder(workType)"
          style="width: 260px" clearable @keyup.enter="search" @clear="search" />
        <el-button type="primary" @click="search">查询</el-button>
        <el-button @click="resetQuery">重置</el-button>
      </div>
      <div class="qms-toolbar__right">
        <TableColumnSettings :settings="columnSettings" />
        <el-button type="primary" @click="openRegistration">新增登记</el-button>
      </div>
    </div>

    <div class="qms-page__body">
      <el-table v-loading="loading" :data="rows" row-key="id" class="qms-table" border stripe height="100%">
        <el-table-column v-for="column in visibleColumns" :key="column.key" :prop="column.key" :label="column.label" :min-width="column.minWidth" show-overflow-tooltip>
          <template #default="{ row }">{{ cellText(row, column.key) }}</template>
        </el-table-column>
        <template #empty>
          <div v-if="listError" role="alert">{{ listError }} <el-button link type="primary" @click="load">重试</el-button></div>
          <span v-else-if="!loading">{{ appliedSearch ? '没有匹配的' : '暂无' }}{{ registrationLabel }}</span>
        </template>
      </el-table>
    </div>

    <div class="qms-pager">
      <el-pagination :current-page="page" :page-size="pageSize" :total="total" :page-sizes="[20, 30, 50, 100]"
        :disabled="loading || Boolean(listError)" layout="total, sizes, prev, pager, next, jumper"
        @update:current-page="changePage" @update:page-size="changePageSize" />
    </div>

    <el-dialog v-model="visible" :title="`新增${registrationLabel}`" class="receipt-registration-editor" width="min(760px, calc(100% - 24px))"
      :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving" destroy-on-close>
      <el-form label-position="top" :model="form" :disabled="saving" @submit.prevent="submit">
        <el-row :gutter="16">
          <el-col :xs="24" :sm="10">
            <el-form-item :label="documentLabel" required :error="errors.document_no">
              <el-input v-model="form.document_no" maxlength="128" @input="clearField('document_no')" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="5">
            <el-form-item label="行号" required :error="errors.line_no">
              <el-input v-model="form.line_no" maxlength="64" @input="clearField('line_no')" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="9">
            <el-form-item label="批号" required :error="errors.lot_no">
              <el-input v-model="form.lot_no" maxlength="128" @input="clearField('lot_no')" />
            </el-form-item>
          </el-col>
          <el-col v-if="isSalesReturn" :xs="24" :sm="12">
            <el-form-item :label="salesOrderNoLabel" required :error="errors.sales_order_no">
              <el-input v-model="form.sales_order_no" :maxlength="salesOrderNoMaxLength" @input="clearField('sales_order_no')" />
            </el-form-item>
          </el-col>
          <el-col v-if="isProductionReturn" :xs="24" :sm="12">
            <el-form-item :label="shopTaskNoLabel" required :error="errors.shop_task_no">
              <el-input v-model="form.shop_task_no" @input="clearField('shop_task_no')" />
            </el-form-item>
          </el-col>
          <template v-if="isTransfer">
            <el-col :xs="24" :sm="12">
              <el-form-item label="移出库房" required :error="errors.from_warehouse">
                <el-input v-model="form.from_warehouse" maxlength="128" @input="clearWarehouses" />
              </el-form-item>
            </el-col>
            <el-col :xs="24" :sm="12">
              <el-form-item label="移入库房" required :error="errors.to_warehouse">
                <el-input v-model="form.to_warehouse" maxlength="128" @input="clearWarehouses" />
              </el-form-item>
            </el-col>
          </template>
          <el-col :span="24">
            <el-form-item label="启用产品" required :error="errors.material_id">
              <el-select v-model="form.material_id" filterable remote clearable :remote-method="searchProducts"
                :loading="productsLoading" placeholder="产品编码或名称" style="width: 100%"
                @change="clearField('material_id')">
                <el-option v-for="product in products" :key="product.id" :value="product.id" :label="productLabel(product)" />
                <template #loading>
                  <div role="status" class="receipt-product-feedback">正在加载启用产品</div>
                </template>
                <template #empty>
                  <div v-if="productsError" role="alert" class="receipt-product-feedback">
                    {{ productsError }} <el-button link type="primary" @click="loadProducts(1)">重试</el-button>
                  </div>
                  <div v-else class="receipt-product-feedback">没有匹配的启用产品</div>
                </template>
                <template v-if="moreProducts || productsError" #footer>
                  <el-button v-if="moreProducts && !productsError" link type="primary" :loading="productsLoading"
                    @click="loadProducts(productPage + 1)">加载更多产品</el-button>
                  <div v-else-if="productsError && products.length" role="alert">
                    {{ productsError }} <el-button link type="primary" @click="loadProducts(productPage + 1)">重试</el-button>
                  </div>
                </template>
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12">
            <el-form-item label="送检量" required :error="errors.submitted_quantity">
              <el-input v-model="form.submitted_quantity" inputmode="decimal" maxlength="19"
                @input="clearField('submitted_quantity')" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12">
            <el-form-item label="单位" required :error="errors.unit">
              <el-input v-model="form.unit" maxlength="32" @input="clearField('unit')" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-alert v-if="formError" :title="formError" type="error" :closable="false" show-icon />
      </el-form>
      <template #footer>
        <el-button :disabled="saving" @click="visible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submit">保存登记</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  createManualRegistration, isManualRegistrationWorkType, isValidSubmittedQuantity, listManualRegistrationMaterials,
  listManualRegistrations, manualDocumentLabel, manualRegistrationSearchPlaceholder, processExecutionError, processExecutionErrorCode,
  processWorkTypeFromMeta, salesOrderNoLabel, salesOrderNoMaxLength, shopTaskNoLabel, shopTaskNoMaxLength,
  type ManualRegistrationMaterial, type ManualRegistrationSource, type ProductionReturnRegistrationInput,
  type SalesReturnRegistrationInput, type TransferRegistrationInput,
} from '@/api/processExecution'
import TableColumnSettings from '@/components/TableColumnSettings.vue'
import { useTableColumns } from '@/composables/useTableColumns'
import { useUserStore } from '@/stores/user'

const user = useUserStore()
const routeWorkType = processWorkTypeFromMeta(useRoute().meta.workType)
const workType = isManualRegistrationWorkType(routeWorkType) ? routeWorkType : 'finished-receipt'
const isTransfer = workType === 'transfer'
const isSalesReturn = workType === 'sales-return'
const isProductionReturn = workType === 'production-return'
const registrationLabel = {
  'finished-receipt': '完工送检登记', shipment: '发货送检登记', transfer: '移库送检登记',
  'sales-return': '销售退货送检登记', 'production-return': '生产退料送检登记',
}[workType]
const documentLabel = manualDocumentLabel(workType)
const columnSettings = useTableColumns({
  accountKey: () => user.user?.id, pageKey: 'qc-finished-receipt-registration',
  columns: [
    { key: 'document_no', label: documentLabel, minWidth: 150 },
    ...(isSalesReturn ? [{ key: 'sales_order_no', label: salesOrderNoLabel, minWidth: 150 }] : []),
    ...(isProductionReturn ? [{ key: 'shop_task_no', label: shopTaskNoLabel, minWidth: 150 }] : []),
    { key: 'line_no', label: '行号', minWidth: 82 },
    { key: 'lot_no', label: '批号', minWidth: 138 },
    ...(isTransfer ? [
      { key: 'from_warehouse', label: '移出库房', minWidth: 130 },
      { key: 'to_warehouse', label: '移入库房', minWidth: 130 },
    ] : []),
    { key: 'product_code', label: '产品编码', minWidth: 138 },
    { key: 'product_name', label: '产品名称', minWidth: 150 },
    { key: 'product_spec', label: '产品规格', minWidth: 140 },
    { key: 'submitted_quantity', label: '送检量', minWidth: 110 },
    { key: 'unit', label: '单位', minWidth: 78 },
    { key: 'registered_at', label: '登记时间', minWidth: 175 },
  ],
})
const visibleColumns = columnSettings.visibleColumns
function cellText(row: ManualRegistrationSource, key: string): string {
  if (key === 'registered_at') return formatRegisteredAt(row)
  const value = (row as unknown as Record<string, unknown>)[key]
  return value === null || value === undefined || value === '' ? '—' : String(value)
}

const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const keyword = ref('')
const appliedSearch = ref('')
const rows = ref<ManualRegistrationSource[]>([])
const loading = ref(true)
const listError = ref('')
let listRequest = 0

const dateFormat = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
})

function formatRegisteredAt(row: ManualRegistrationSource) {
  const date = new Date(row.registered_at)
  return Number.isNaN(date.getTime()) ? '—' : dateFormat.format(date)
}

async function load() {
  const request = ++listRequest
  loading.value = true
  listError.value = ''
  try {
    const { data } = await listManualRegistrations(workType, { search: appliedSearch.value, page: page.value, pageSize: pageSize.value })
    if (request !== listRequest) return
    rows.value = data.records
    total.value = data.total
  } catch (error) {
    if (request !== listRequest) return
    rows.value = []
    total.value = 0
    listError.value = processExecutionError(error, `${registrationLabel}加载失败。`)
  } finally {
    if (request === listRequest) loading.value = false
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
  if (page.value === value) return
  page.value = value
  void load()
}

function changePageSize(value: number) {
  if (pageSize.value === value) return
  pageSize.value = value
  search()
}

type EntryForm = Omit<TransferRegistrationInput & SalesReturnRegistrationInput & ProductionReturnRegistrationInput, 'material_id'> & { material_id: number | undefined }
const emptyForm = (): EntryForm => ({
  document_no: '', line_no: '', lot_no: '', material_id: undefined, submitted_quantity: '', unit: '',
  from_warehouse: '', to_warehouse: '', sales_order_no: '', shop_task_no: '',
})
const form = ref(emptyForm())
const errors = ref<Partial<Record<keyof EntryForm, string>>>({})
const visible = ref(false)
const saving = ref(false)
const formError = ref('')
const productSearch = ref('')
const productPage = ref(0)
const productTotal = ref(0)
const products = ref<ManualRegistrationMaterial[]>([])
const productsLoading = ref(false)
const productsError = ref('')
let productRequest = 0
const moreProducts = computed(() => products.value.length < productTotal.value)

function openRegistration() {
  form.value = emptyForm()
  errors.value = {}
  formError.value = ''
  productRequest++
  productsLoading.value = false
  productSearch.value = ''
  products.value = []
  productPage.value = 0
  productTotal.value = 0
  productsError.value = ''
  visible.value = true
  searchProducts('')
}

function clearField(field: keyof EntryForm) {
  delete errors.value[field]
  formError.value = ''
}

function clearWarehouses() {
  clearField('from_warehouse')
  clearField('to_warehouse')
}

function productLabel(product: ManualRegistrationMaterial) {
  return [product.code, product.name, product.spec].filter(Boolean).join(' / ')
}

function searchProducts(value: string) {
  const searchText = value.trim()
  if (searchText === productSearch.value && (productsLoading.value || productPage.value === 1)) return
  productSearch.value = searchText
  products.value = []
  productPage.value = 0
  productTotal.value = 0
  void loadProducts(1)
}

async function loadProducts(nextPage: number) {
  const request = ++productRequest
  productsLoading.value = true
  productsError.value = ''
  try {
    const { data } = await listManualRegistrationMaterials(workType, { search: productSearch.value, page: nextPage, pageSize: 30 })
    if (request !== productRequest || !visible.value) return
    products.value = nextPage === 1 ? data.records : [...products.value, ...data.records]
    productPage.value = data.current
    productTotal.value = data.total
  } catch (error) {
    if (request === productRequest) productsError.value = processExecutionError(error, '启用产品加载失败。')
  } finally {
    if (request === productRequest) productsLoading.value = false
  }
}

async function submit() {
  if (saving.value) return
  formError.value = ''
  const { material_id } = form.value
  const document_no = form.value.document_no.trim()
  const line_no = form.value.line_no.trim()
  const lot_no = form.value.lot_no.trim()
  const submitted_quantity = form.value.submitted_quantity.trim()
  const unit = form.value.unit.trim()
  const from_warehouse = form.value.from_warehouse.trim()
  const to_warehouse = form.value.to_warehouse.trim()
  const sales_order_no = form.value.sales_order_no.trim()
  const shop_task_no = form.value.shop_task_no.trim()
  const invalid: typeof errors.value = {}
  if (!document_no) invalid.document_no = `${documentLabel}不能为空。`
  if (!line_no) invalid.line_no = '行号不能为空。'
  if (!lot_no) invalid.lot_no = '批号不能为空。'
  if (!material_id) invalid.material_id = '请选择启用产品。'
  if (!isValidSubmittedQuantity(submitted_quantity)) invalid.submitted_quantity = '送检量须为正数，最多 12 位整数和 6 位小数。'
  if (!unit) invalid.unit = '单位不能为空。'
  if (isTransfer) {
    if (!from_warehouse) invalid.from_warehouse = '移出库房不能为空。'
    if (!to_warehouse) invalid.to_warehouse = '移入库房不能为空。'
    else if (from_warehouse === to_warehouse) invalid.to_warehouse = '移入库房不得与移出库房相同。'
  }
  if (isSalesReturn) {
    if (!sales_order_no) invalid.sales_order_no = `${salesOrderNoLabel}不能为空。`
    else if (sales_order_no.length > salesOrderNoMaxLength) invalid.sales_order_no = `${salesOrderNoLabel}不能超过 ${salesOrderNoMaxLength} 个字符。`
  }
  if (isProductionReturn) {
    if (!shop_task_no) invalid.shop_task_no = `${shopTaskNoLabel}不能为空。`
    else if ([...shop_task_no].length > shopTaskNoMaxLength) invalid.shop_task_no = `${shopTaskNoLabel}不能超过 ${shopTaskNoMaxLength} 个字符。`
  }
  errors.value = invalid
  if (Object.keys(invalid).length || !material_id) return

  saving.value = true
  try {
    const input = { document_no, line_no, lot_no, material_id, submitted_quantity, unit }
    const receipt = workType === 'transfer'
      ? await createManualRegistration(workType, { ...input, from_warehouse, to_warehouse })
      : workType === 'sales-return'
        ? await createManualRegistration(workType, { ...input, sales_order_no })
        : workType === 'production-return'
          ? await createManualRegistration(workType, { ...input, shop_task_no })
          : await createManualRegistration(workType, input)
    ElMessage.success(`${registrationLabel}成功：${receipt.document_no} / ${receipt.line_no} / ${receipt.lot_no}`)
    visible.value = false
    resetQuery()
  } catch (error) {
    formError.value = processExecutionErrorCode(error) === 'duplicate_registration'
      ? `该${documentLabel}、行号和批号已登记，请核对后重试。`
      : processExecutionError(error, `${registrationLabel}失败。`)
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<style scoped>
/* Hallmark · shape: app screen · genre: modern-minimal · theme: existing QMS · signature: receipt ledger · v2.0.0 */
/* Critique: Receipt identity, product, and registered quantity precede time; the form retains the workspace’s native controls. */
.receipt-product-feedback {
  padding: 8px 12px;
}
.receipt-registration :deep(:focus-visible), .receipt-registration-editor :deep(:focus-visible) {
  outline: 2px solid var(--el-color-primary-dark-2);
  outline-offset: -2px;
}
</style>
