<template>
  <div class="qms-page directory-page">
    <div class="directory-heading">
      <h1>{{ config.title }}</h1>
      <p>{{ config.description }}</p>
    </div>
    <div class="directory-grid" :class="{ 'with-tree': personnel }">
      <aside v-if="personnel" class="department-pane" aria-labelledby="department-heading">
        <h2 id="department-heading">部门组织</h2>
        <button type="button" class="department-root" :aria-pressed="selectedDept === null" @click="selectDept(null)">全部部门</button>
        <div class="department-scroll" :aria-busy="deptLoading">
          <el-skeleton v-if="deptLoading" :rows="4" />
          <div v-else-if="deptError" class="feedback" role="alert">
            {{ deptError }} <el-button link type="primary" @click="loadDepartments">重试</el-button>
          </div>
          <el-tree v-else-if="departments.length" ref="departmentTree" :data="departments" :props="{ label: 'name', children: 'children' }"
            node-key="id" :current-node-key="selectedDept ?? undefined" :expand-on-click-node="false" highlight-current
            @node-click="onDeptClick">
            <template #default="{ data }">
              <span class="department-label" :title="data.name">{{ data.name }}</span>
              <small v-if="data.is_active === false" class="department-status">停用</small>
            </template>
          </el-tree>
          <p v-else class="feedback">暂无部门。仍可查看全部人员或建立未分配部门的档案。</p>
        </div>
      </aside>
      <section class="directory-list" :aria-label="`${config.title}列表`">
        <div class="qms-toolbar directory-toolbar">
          <div class="toolbar-filters">
            <el-input v-model="keyword" aria-label="关键词" class="keyword-control" :placeholder="config.searchHint"
              clearable @keyup.enter="search" @clear="search" />
            <el-select v-model="status" aria-label="启停状态" class="status-control" placeholder="全部状态" clearable @change="search">
              <el-option label="启用" value="true" /><el-option label="停用" value="false" />
            </el-select>
            <el-button @click="search">查询</el-button><el-button @click="resetSearch">重置</el-button>
          </div>
          <div class="qms-toolbar__right toolbar-actions">
            <TableColumnSettings :settings="columnSettings" />
            <el-button type="primary" :disabled="busy" @click="openEditor()">新增{{ config.entity }}</el-button>
          </div>
        </div>
        <div class="directory-table">
          <el-table v-loading="loading" :data="rows" row-key="id" class="qms-table" height="100%" border stripe>
            <el-table-column label="序号" align="center" width="66">
              <template #default="{ $index }">{{ (page - 1) * pageSize + $index + 1 }}</template>
            </el-table-column>
            <el-table-column v-for="column in visibleColumns" :key="column.key" :prop="column.key" :label="column.label"
              :min-width="column.minWidth" :width="column.width" :show-overflow-tooltip="column.key !== 'is_active'">
              <template #default="{ row }">
                <el-tag v-if="column.key === 'is_active'" :type="row.is_active ? 'success' : 'info'" size="small">
                  {{ row.is_active ? '启用' : '停用' }}
                </el-tag>
                <template v-else>{{ cellText(row, column.key) }}</template>
              </template>
            </el-table-column>
            <el-table-column label="操作" fixed="right" width="126">
              <template #default="{ row }">
                <el-button link type="primary" :disabled="busy" @click="openEditor(row)">编辑</el-button>
                <el-button link type="primary" :disabled="busy" @click="toggle(row)">{{ row.is_active ? '停用' : '启用' }}</el-button>
              </template>
            </el-table-column>
            <template #empty>
              <div v-if="listError" class="feedback" role="alert">
                {{ listError }} <el-button link type="primary" @click="load">重试</el-button>
              </div>
              <div v-else-if="!loading" class="feedback">
                <template v-if="appliedKeyword || status || selectedDept !== null">
                  没有符合条件的{{ config.entity }}记录。 <el-button link type="primary" @click="resetSearch">清除筛选</el-button>
                </template>
                <template v-else>尚无{{ config.entity }}记录。 <el-button link type="primary" :disabled="busy" @click="openEditor()">新增</el-button></template>
              </div>
            </template>
          </el-table>
        </div>
        <div class="qms-pager directory-pager">
          <el-pagination :current-page="page" :page-size="pageSize" :total="total" :page-sizes="pageSizes" :pager-count="5"
            :disabled="loading || busy" layout="total, sizes, prev, pager, next, jumper"
            @update:current-page="changePage" @update:page-size="changePageSize" />
        </div>
      </section>
    </div>
    <el-dialog v-model="editorVisible" :title="`${editingId === null ? '新增' : '编辑'}${config.entity}`"
      width="min(640px, calc(100% - 24px))" :close-on-click-modal="false" :show-close="!saving" :close-on-press-escape="!saving" destroy-on-close>
      <div class="directory-editor">
        <el-alert v-if="editorError" :title="editorError" type="error" show-icon :closable="false" class="editor-alert" />
        <el-form :model="form" label-width="112px" :disabled="saving" @submit.prevent="save">
          <el-form-item :label="config.codeLabel" prop="code" :error="fieldErrors.code">
            <el-input :model-value="form.code" :maxlength="64" :readonly="!personnel && supplierCodeLocked" @update:model-value="setCode" />
            <div v-if="!fieldErrors.code && (personnel || codeState === 'loading' || codeState === 'failed')"
              class="field-note" role="status">{{ codeHint }}</div>
          </el-form-item>
          <el-form-item :label="config.nameLabel" prop="name" required :error="fieldErrors.name">
            <el-input v-model="form.name" :maxlength="128" @input="clearFieldError('name')" />
          </el-form-item>
          <el-form-item v-if="personnel" label="所属部门" prop="dept" :error="fieldErrors.dept">
            <el-select :model-value="form.dept" :loading="deptLoading" class="department-select" filterable clearable
              placeholder="未分配部门" @update:model-value="setDept">
              <el-option v-for="dept in departmentOptions" :key="dept.id" :value="dept.id" :label="dept.label" :disabled="dept.disabled" />
            </el-select>
            <div v-if="deptError" class="field-note" role="alert">
              {{ deptError }} <el-button link type="primary" @click="loadDepartments">重试</el-button>
            </div>
          </el-form-item>
          <el-form-item v-for="field in config.fields" :key="field.key" :label="field.label" :prop="field.key" :error="fieldErrors[field.key]">
            <el-input v-model="form[field.key]" :type="field.type ?? 'text'" :maxlength="field.maxlength" :rows="2"
              :inputmode="field.key === 'tax_rate' ? 'decimal' : undefined" @input="clearFieldError(field.key)" />
          </el-form-item>
          <el-form-item v-if="!personnel" label="报价标志" prop="quotation_enabled" :error="fieldErrors.quotation_enabled">
            <el-select v-model="form.quotation_enabled" class="supplier-quotation" @change="clearFieldError('quotation_enabled')">
              <el-option label="未维护" value="unset" />
              <el-option label="是" value="yes" />
              <el-option label="否" value="no" />
            </el-select>
          </el-form-item>
          <el-form-item label="启停状态" prop="is_active" :error="fieldErrors.is_active">
            <el-switch v-model="form.is_active" active-text="启用" inactive-text="停用" @change="clearFieldError('is_active')" />
          </el-form-item>
        </el-form>
      </div>
      <template #footer>
        <el-button :disabled="saving" @click="editorVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { isAxiosError } from 'axios'
import request from '@/api/request'
import { suggestInspectionCode } from '@/api/inspectionConfig'
import TableColumnSettings from '@/components/TableColumnSettings.vue'
import { useTableColumns, type TableColumnDefinition } from '@/composables/useTableColumns'
import { useUserStore } from '@/stores/user'

type Data = Record<string, unknown>
type DirectoryRow = Data & { id: number; code: string; name: string; is_active: boolean }
type Dept = { id: number; name: string; is_active?: boolean; children?: Dept[] }
type DeptOption = { id: number; label: string; disabled?: boolean }
type Column = TableColumnDefinition & { minWidth?: number }
type EditorForm = ReturnType<typeof newForm>
type TextKey = Exclude<keyof EditorForm, 'dept' | 'is_active' | 'quotation_enabled'>
type Field = { key: TextKey; label: string; type?: 'textarea'; maxlength?: number }
const endpoints = { personnel: '/md/personnel/', suppliers: '/md/suppliers/' } as const
const basicColumns: Column[] = [
  { key: 'is_active', label: '状态', width: 82 },
  { key: 'created_by_name', label: '创建人', minWidth: 96 }, { key: 'created_at', label: '创建时间', minWidth: 157 },
  { key: 'updated_by_name', label: '更新人', minWidth: 96 }, { key: 'updated_at', label: '更新时间', minWidth: 157 },
]
const contactFields: Field[] = [
  { key: 'phone', label: '联系电话', maxlength: 32 }, { key: 'email', label: '电子邮箱', maxlength: 254 },
]
const remarkField: Field = { key: 'remark', label: '备注', type: 'textarea' }
const configs = {
  personnel: {
    title: '人员档案', entity: '人员', codeLabel: '人员工号', nameLabel: '人员姓名',
    description: '维护独立的业务人员档案，不创建登录账号，也不分配系统权限。', searchHint: '工号 / 姓名 / 岗位 / 联系方式',
    columns: [
      { key: 'code', label: '人员工号', minWidth: 120 }, { key: 'name', label: '人员姓名', minWidth: 130 },
      { key: 'dept_name', label: '所属部门', minWidth: 130 }, { key: 'position', label: '岗位', minWidth: 128 },
      { key: 'phone', label: '联系电话', minWidth: 118 }, { key: 'email', label: '电子邮箱', minWidth: 155 }, ...basicColumns,
    ] as Column[],
    fields: [{ key: 'position', label: '岗位', maxlength: 128 }, ...contactFields, remarkField] as Field[],
  },
  suppliers: {
    title: '供应商档案', entity: '供应商', codeLabel: '供应商编号', nameLabel: '供应商名称',
    description: '维护供应商资料；编辑档案不会回写历史到货记录。', searchHint: '供应商编号 / 名称 / 类型',
    columns: [
      { key: 'code', label: '供应商编号', minWidth: 132 }, { key: 'name', label: '供应商名称', minWidth: 160 },
      { key: 'address', label: '联系地址', minWidth: 170 }, { key: 'tax_rate', label: '税率', width: 90 },
      { key: 'supplier_type', label: '供应商类型', minWidth: 125 },
      { key: 'payment_terms', label: '付款条件', minWidth: 125 },
      { key: 'settlement_method', label: '结算方式', minWidth: 125 },
      { key: 'bank_name', label: '开户行', minWidth: 150, visible: false },
      { key: 'order_acceptance_method', label: '供应商接单方式', minWidth: 135 },
      { key: 'quotation_enabled', label: '报价标志', width: 100 }, ...basicColumns,
      { key: 'contact_name', label: '联系人', minWidth: 105, visible: false }, { key: 'phone', label: '联系电话', minWidth: 115, visible: false },
    ] as Column[],
    fields: [
      { key: 'address', label: '联系地址', maxlength: 255 }, { key: 'tax_rate', label: '税率（%）' },
      { key: 'supplier_type', label: '供应商类型', maxlength: 64 }, { key: 'contact_name', label: '联系人', maxlength: 64 },
      ...contactFields,
      { key: 'payment_terms', label: '付款条件', maxlength: 128 },
      { key: 'settlement_method', label: '结算方式', maxlength: 128 },
      { key: 'bank_name', label: '开户行', maxlength: 255 },
      { key: 'order_acceptance_method', label: '供应商接单方式', maxlength: 128 },
      remarkField,
    ] as Field[],
  },
} as const
const route = useRoute()
const user = useUserStore()
const variant = computed(() => route.name === 'md-personnel' ? 'personnel' : 'suppliers')
const personnel = computed(() => variant.value === 'personnel')
const config = computed(() => configs[variant.value])
const endpoint = computed(() => endpoints[variant.value])
const columnSettings = useTableColumns({ accountKey: () => user.user?.id, pageKey: () => `md-${variant.value}`, columns: () => config.value.columns })
const { visibleColumns } = columnSettings
const dateFormat = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
const rows = ref<DirectoryRow[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(30)
const pageSizes = [20, 30, 50, 100]
const loading = ref(false)
const listError = ref('')
const keyword = ref('')
const appliedKeyword = ref('')
const status = ref('')
const selectedDept = ref<number | null>(null)
const departments = ref<Dept[]>([])
const departmentTree = ref<{ setCurrentKey: (key: number | null, shouldAutoExpandParent?: boolean) => void }>()
const deptLoading = ref(false)
const deptError = ref('')
const saving = ref(false)
const mutating = ref(false)
const busy = computed(() => saving.value || mutating.value)
let active = true
let listSeq = 0
let deptSeq = 0

function record(value: unknown): Data | undefined {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? value as Data : undefined
}
function text(value: unknown) { return typeof value === 'string' || typeof value === 'number' ? String(value) : '' }
function errors(value: unknown): string[] {
  if (typeof value === 'string') return value.trim() ? [value] : []
  if (Array.isArray(value)) return value.flatMap(errors)
  return Object.values(record(value) ?? {}).flatMap(errors)
}
class ApiError extends Error {
  constructor(readonly body: Data) { super('请求失败') }
}
function unwrap<T>(response: unknown): T {
  const body = record(response)
  if (typeof body?.code !== 'number') return response as T
  if (body.code !== 0) throw new ApiError(body)
  return body.data as T
}
function serverError(error: unknown) {
  if (error instanceof ApiError) return error.body
  return isAxiosError(error) ? record(error.response?.data) : undefined
}
function errorText(error: unknown, fallback: string) {
  const data = serverError(error)
  return errors(data?.msg ?? data?.detail ?? data?.non_field_errors ?? data).join('；') || fallback
}
function cellText(row: DirectoryRow, key: string) {
  const value = row[key]
  if (key === 'created_at' || key === 'updated_at') {
    const date = new Date(text(value))
    return Number.isNaN(date.getTime()) ? '—' : dateFormat.format(date)
  }
  if (key === 'tax_rate' && value != null && value !== '') return `${text(value)}%`
  if (key === 'quotation_enabled') return value === true ? '是' : value === false ? '否' : '未维护'
  if (key === 'dept_name' && row.dept == null) return '未分配'
  return text(value) || '—'
}
function ownsContext(current: string) { return active && current === endpoint.value }
async function load() {
  const current = endpoint.value
  const seq = ++listSeq
  loading.value = true
  listError.value = ''
  try {
    const data = unwrap<{ records: DirectoryRow[]; total: number }>(await request.get<unknown, unknown>(current, { params: {
      page: page.value, pageSize: pageSize.value, search: appliedKeyword.value || undefined, is_active: status.value || undefined,
      dept: personnel.value ? selectedDept.value ?? undefined : undefined,
    } }))
    if (!ownsContext(current) || seq !== listSeq) return
    if (!Array.isArray(data?.records) || typeof data.total !== 'number') throw new Error('分页格式无效')
    rows.value = data.records
    total.value = data.total
  } catch (error) {
    if (!ownsContext(current) || seq !== listSeq) return
    if (page.value > 1 && isAxiosError(error) && error.response?.status === 404) {
      page.value = 1
      void load()
      return
    }
    rows.value = []
    total.value = 0
    listError.value = errorText(error, `加载${config.value.entity}列表失败。`)
  } finally { if (ownsContext(current) && seq === listSeq) loading.value = false }
}
function search() { appliedKeyword.value = keyword.value.trim(); page.value = 1; void load() }
function resetSearch() {
  keyword.value = ''; status.value = ''; selectedDept.value = null
  departmentTree.value?.setCurrentKey(null)
  search()
}
function selectDept(id: number | null) {
  if (selectedDept.value === id) return
  selectedDept.value = id
  departmentTree.value?.setCurrentKey(id)
  page.value = 1
  void load()
}
function onDeptClick(node: Dept) { selectDept(node.id) }
function changePage(next: number) { if (next !== page.value) { page.value = next; void load() } }
function changePageSize(next: number) { if (next !== pageSize.value) { pageSize.value = next; page.value = 1; void load() } }

function treeFrom(data: unknown[]): Dept[] {
  // The API returns flat parent IDs; normalize orphaned nodes and guard against cycles.
  const entries = new Map<number, { node: Dept; parent: number | null }>()
  function visit(nodes: unknown[], inherited: number | null = null) {
    for (const value of nodes) {
      const row = record(value)
      if (typeof row?.id !== 'number' || entries.has(row.id)) continue
      const node: Dept = { id: row.id, name: text(row.name) || `部门 #${row.id}`, is_active: row.is_active !== false, children: [] }
      entries.set(row.id, { node, parent: typeof row.parent === 'number' ? row.parent : inherited })
      if (Array.isArray(row.children)) visit(row.children, row.id)
    }
  }
  visit(data)
  const roots: Dept[] = []
  for (const { node, parent } of entries.values()) {
    const seen = new Set([node.id])
    let ancestor = parent
    while (ancestor !== null && !seen.has(ancestor)) {
      seen.add(ancestor)
      ancestor = entries.get(ancestor)?.parent ?? null
    }
    const target = parent === null || ancestor !== null ? undefined : entries.get(parent)
    if (target) target.node.children?.push(node)
    else roots.push(node)
  }
  return roots
}
async function loadDepartments() {
  const seq = ++deptSeq
  deptLoading.value = true
  deptError.value = ''
  try {
    const response = unwrap<unknown>(await request.get<unknown, unknown>('/md/personnel/departments/'))
    if (!active || !personnel.value || seq !== deptSeq) return
    const data = Array.isArray(response) ? response : record(response)?.records
    if (!Array.isArray(data)) throw new Error('部门数据格式无效')
    departments.value = treeFrom(data)
  } catch (error) {
    if (active && personnel.value && seq === deptSeq) deptError.value = errorText(error, '部门组织加载失败。')
  } finally { if (seq === deptSeq) deptLoading.value = false }
}
const flattenedDepts = computed(() => {
  const options: DeptOption[] = []
  function flatten(nodes: Dept[], parents: string[] = []) {
    for (const node of nodes) {
      const path = [...parents, node.name]
      options.push({ id: node.id, label: path.join(' / ') + (node.is_active === false ? '（停用）' : ''), disabled: node.is_active === false })
      flatten(node.children ?? [], path)
    }
  }
  flatten(departments.value)
  return options
})

const nullableSupplierText = ['payment_terms', 'settlement_method', 'bank_name', 'order_acceptance_method'] as const
const nullableTextFields = new Set<string>(['tax_rate', ...nullableSupplierText])
type QuotationState = 'unset' | 'yes' | 'no'
const quotationValue: Record<QuotationState, boolean | null> = { unset: null, yes: true, no: false }
function newForm() {
  return { code: '', name: '', dept: null as number | null, position: '', phone: '', email: '', address: '', tax_rate: '',
    supplier_type: '', contact_name: '', remark: '', is_active: true, payment_terms: '', settlement_method: '',
    bank_name: '', order_acceptance_method: '', quotation_enabled: 'unset' as QuotationState }
}
const form = reactive(newForm())
const baseline = reactive(newForm())
const editorVisible = ref(false)
const editingId = ref<number | null>(null)
const supplierCodeLocked = ref(false)
const editingDeptName = ref('')
const editorError = ref('')
const fieldErrors = reactive<Record<string, string>>({})
const codeTouched = ref(false)
const codeState = ref<'idle' | 'loading' | 'ready' | 'failed'>('idle')
let editorSeq = 0
const departmentOptions = computed(() => form.dept !== null && !flattenedDepts.value.some((node) => node.id === form.dept)
  ? [{ id: form.dept, label: editingDeptName.value || `部门 #${form.dept}`, disabled: true }, ...flattenedDepts.value] : flattenedDepts.value)
const codeHint = computed(() => {
  if (editingId.value !== null) return '可修改原编码。'
  if (codeState.value === 'failed') return '未取得建议编码。可手工填写，或留空由系统生成。'
  if (codeTouched.value) return '可手工填写，留空由系统生成。'
  if (codeState.value === 'loading') return '正在获取建议编码，也可手工填写。'
  return '建议编码可修改，留空由系统生成。'
})
function clearFieldError(key: string) { delete fieldErrors[key]; if (!Object.keys(fieldErrors).length) editorError.value = '' }
function clearErrors() { Object.keys(fieldErrors).forEach((key) => delete fieldErrors[key]); editorError.value = '' }
function setCode(value: string) { codeTouched.value = true; form.code = value; clearFieldError('code') }
function setDept(value: unknown) { form.dept = typeof value === 'number' ? value : null; clearFieldError('dept') }
function fillForm(row?: DirectoryRow) {
  const values = newForm()
  if (row) {
    for (const key of ['code', 'name', ...config.value.fields.map((field) => field.key)] as TextKey[]) values[key] = text(row[key])
    values.dept = typeof row.dept === 'number' ? row.dept : null
    values.is_active = row.is_active
    values.quotation_enabled = row.quotation_enabled === true ? 'yes' : row.quotation_enabled === false ? 'no' : 'unset'
    editingDeptName.value = text(row.dept_name)
  }
  Object.assign(form, values)
  Object.assign(baseline, values)
}
function openEditor(row?: DirectoryRow) {
  if (busy.value) return
  const current = endpoint.value
  const seq = ++editorSeq
  editingId.value = row?.id ?? null
  supplierCodeLocked.value = !personnel.value && Boolean(text(row?.mes_source_id))
  editingDeptName.value = ''
  codeTouched.value = false
  codeState.value = 'idle'
  clearErrors()
  fillForm(row)
  if (!row && personnel.value) form.dept = flattenedDepts.value.find((dept) => dept.id === selectedDept.value && !dept.disabled)?.id ?? null
  editorVisible.value = true
  if (!row) void prefillCode(current, variant.value, seq)
}
async function prefillCode(current: string, resource: string, seq: number) {
  const owns = () => ownsContext(current) && editorVisible.value && editorSeq === seq && editingId.value === null
  codeState.value = 'loading'
  try {
    const suggestion = await suggestInspectionCode({ section: 'masterdata', resource })
    if (!owns()) return
    codeState.value = 'ready'
    if (!codeTouched.value && !saving.value && !fieldErrors.code && !form.code.trim()) form.code = suggestion
  } catch { if (owns()) codeState.value = 'failed' }
}
function validateForm() {
  if (!form.name.trim()) fieldErrors.name = `请填写${config.value.nameLabel}。`
  if (editingId.value !== null && baseline.code && !form.code.trim()) fieldErrors.code = '已有编码不能清空。'
  const email = form.email.trim()
  if (email && !/^\S+@\S+$/.test(email)) fieldErrors.email = '请输入有效电子邮箱。'
  const tax = form.tax_rate.trim()
  if (!personnel.value && tax && (!/^(?:\d+(?:\.\d{1,2})?|\.\d{1,2})$/.test(tax) || Number(tax) > 100)) {
    fieldErrors.tax_rate = '请输入 0 至 100 之间且最多两位小数的税率。'
  }
  return !Object.keys(fieldErrors).length
}
function writePayload() {
  const keys: (keyof EditorForm)[] = ['code', 'name', 'is_active', ...config.value.fields.map((field) => field.key)]
  if (personnel.value) keys.push('dept')
  else keys.push('quotation_enabled')
  const payload: Data = {}
  for (const key of keys) {
    const raw = form[key]
    const before = baseline[key]
    const value = typeof raw === 'string' ? raw.trim() : raw
    const old = typeof before === 'string' ? before.trim() : before
    if (key === 'code' && !value) continue
    if (editingId.value === null || value !== old) {
      payload[key] = key === 'quotation_enabled' ? quotationValue[form.quotation_enabled]
        : nullableTextFields.has(key) ? value || null : value
    }
  }
  return payload
}
async function save() {
  if (busy.value || !editorVisible.value) return
  const current = endpoint.value
  const seq = editorSeq
  const id = editingId.value
  clearErrors()
  if (!validateForm()) { editorError.value = '请修正标注的档案信息。'; return }
  const payload = writePayload()
  if (id !== null && !Object.keys(payload).length) { editorVisible.value = false; return }
  saving.value = true
  try {
    unwrap(id === null ? await request.post<unknown, unknown>(current, payload)
      : await request.patch<unknown, unknown>(`${current}${id}/`, payload))
    if (!ownsContext(current) || seq !== editorSeq) return
    editorVisible.value = false
    ElMessage.success('档案已保存')
    page.value = 1
    await load()
  } catch (error) {
    if (!ownsContext(current) || seq !== editorSeq) return
    const body = serverError(error)
    const err = record(body?.errors) ?? record(body?.data) ?? body
    for (const key of Object.keys(form)) {
      const issue = errors(err?.[key])
      if (issue.length) fieldErrors[key] = issue.join('；')
    }
    editorError.value = errors(body?.msg ?? body?.detail ?? err?.non_field_errors).join('；')
      || (Object.keys(fieldErrors).length ? '请修正标注的档案信息。' : errorText(error, '保存失败，请重试。'))
  } finally { saving.value = false }
}
async function toggle(row: DirectoryRow) {
  if (busy.value) return
  const current = endpoint.value
  const action = row.is_active ? '停用' : '启用'
  mutating.value = true
  try {
    const confirmed = await ElMessageBox.confirm(`确认${action}「${row.name}」？${row.is_active ? '停用后保留档案和历史记录。' : ''}`,
      `${action}确认`, { type: row.is_active ? 'warning' : 'info', confirmButtonText: action, cancelButtonText: '取消' }).then(() => true, () => false)
    if (!confirmed || !ownsContext(current)) return
    unwrap(await request.patch<unknown, unknown>(`${current}${row.id}/`, { is_active: !row.is_active }))
    if (!ownsContext(current)) return
    ElMessage.success(`已${action}`)
    if (status.value && rows.value.length === 1 && rows.value[0].id === row.id && page.value > 1) page.value--
    await load()
  } catch (error) { if (ownsContext(current)) ElMessage.error(errorText(error, `${action}失败，请重试。`)) }
  finally { mutating.value = false }
}
watch(variant, () => {
  editorSeq++
  deptSeq++
  editorVisible.value = false
  rows.value = []
  total.value = 0
  departments.value = []
  deptError.value = ''
  deptLoading.value = false
  resetSearch()
  if (personnel.value) void loadDepartments()
}, { immediate: true })
onBeforeUnmount(() => { active = false })
</script>

<style scoped>
/* Hallmark · shape: app screen · genre: modern-minimal · theme: QMS MES reference · signature: departments alongside personnel records · v2.0.0 */
/* Hallmark · pre-emit critique: P3 H4 E4 S4 R5 V3 · weakest: V, keep familiar directory tables and expand the hierarchy only on the personnel route. */
.directory-page, .directory-editor { --space-1: 4px; --space-2: 8px; --space-3: 12px; --space-4: 16px; --space-5: 20px; min-width: 0; }
.directory-heading { padding: var(--space-3) var(--space-5); border-bottom: 1px solid var(--el-border-color-light); }
h1, h2 { margin: 0; min-width: 0; overflow-wrap: break-word; text-wrap: balance; }
h1 { font-size: var(--el-font-size-large); }
h2 { font-size: var(--el-font-size-base); }
.directory-heading p { margin: var(--space-1) 0 0; color: var(--el-text-color-secondary); font-size: var(--el-font-size-small); }
.directory-grid { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr); }
.directory-grid.with-tree { grid-template-columns: minmax(176px, 220px) minmax(0, 1fr); }
.department-pane { display: flex; flex-direction: column; gap: var(--space-2); min-width: 0; min-height: 0;
  padding: var(--space-3); background: var(--el-fill-color-lighter); border-right: 1px solid var(--el-border-color-light); }
.department-root { display: block; width: 100%; min-height: 34px; text-align: left; padding: var(--space-1) var(--space-2);
  border: 1px solid transparent; border-radius: var(--el-border-radius-base); background: transparent;
  color: var(--el-text-color-primary); font: inherit; cursor: pointer; }
.department-root:hover { background: var(--el-fill-color-light); }
.department-root:active { background: var(--el-color-primary-light-8); }
.department-root[aria-pressed='true'] { border-color: var(--el-color-primary-light-7); background: var(--el-color-primary-light-9); font-weight: 600; }
.department-scroll { min-height: 0; overflow: auto; }
.department-scroll :deep(.el-tree) { background: transparent; }
.department-scroll :deep(.el-tree-node__content) { height: 34px; }
.department-label { white-space: nowrap; text-overflow: ellipsis; overflow: clip; }
.department-status { margin-left: var(--space-2); color: var(--el-text-color-secondary); }
.directory-list { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
.directory-toolbar { min-height: 52px; height: auto; padding: var(--space-2) var(--space-3); flex-wrap: wrap; }
.toolbar-filters, .toolbar-actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); }
.toolbar-filters :deep(.el-button + .el-button), .toolbar-actions :deep(.el-button + .el-button) { margin-left: 0; }
.keyword-control { width: 225px; }
.status-control { width: 110px; }
.directory-table { flex: 1; min-height: 0; min-width: 0; }
.directory-pager { padding: 0 var(--space-3); overflow: auto; }
.feedback { margin: 0; padding: var(--space-2); white-space: normal; color: var(--el-text-color-secondary); line-height: 1.45; }
.directory-editor { max-height: 63dvh; overflow-y: auto; padding: var(--space-1); }
.editor-alert { margin-bottom: var(--space-3); }
.department-select, .supplier-quotation { width: 100%; }
.field-note { flex-basis: 100%; margin-top: var(--space-1); font-size: var(--el-font-size-small); color: var(--el-text-color-secondary); line-height: 1.45; }
.directory-page :focus-visible, .directory-editor :focus-visible { outline: 2px solid var(--el-color-primary-dark-2); outline-offset: -2px; }
.directory-page :deep(button:disabled), .directory-editor :deep(button:disabled) { cursor: not-allowed; opacity: 0.55; }
@media (max-width: 740px) {
  .directory-grid.with-tree { grid-template-columns: minmax(0, 1fr); grid-template-rows: auto minmax(0, 1fr); }
  .department-pane { border-right: 0; border-bottom: 1px solid var(--el-border-color-light); }
  .department-scroll { max-height: 110px; }
  .directory-pager { justify-content: flex-start; }
}
</style>
