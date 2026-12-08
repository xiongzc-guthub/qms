<template>
  <div v-if="definition" class="qms-page config-page">
    <div class="config-heading">
      <h1>{{ definition.title }}</h1>
      <p>{{ definition.description }}</p>
    </div>
    <div class="config-workspace" :class="{ 'has-scope': definition.materialScoped }">
      <aside v-if="definition.materialScoped" class="material-scope" aria-label="物料范围">
        <h2>物料范围</h2>
        <div class="scope-roots">
          <button type="button" class="scope-option" :aria-pressed="view.scope === 'all'" @click="selectScope('all')">
            全部物料
          </button>
          <button v-if="supportsCommonScope" type="button" class="scope-option"
            :aria-pressed="view.scope === 'common'" @click="selectScope('common')">
            通用（未指定物料）
          </button>
        </div>
        <label for="inspection-config-material" class="scope-label">产品物料</label>
        <el-input id="inspection-config-material" v-model="materialKeyword" clearable placeholder="物料编码 / 名称" />
        <el-skeleton v-if="materials.loading" :rows="3" animated class="scope-feedback" />
        <div v-else-if="materials.error" class="scope-feedback" role="alert">
          {{ materials.error }}
          <el-button link type="primary" @click="searchMaterials">重试</el-button>
        </div>
        <div v-else class="scope-materials">
          <button v-for="option in scopeOptions" :key="option.value" type="button" class="scope-option"
            :aria-pressed="view.scope === String(option.value)" @click="selectScope(String(option.value))">
            <span class="scope-option-label" :title="option.label">{{ option.label }}</span>
            <small v-if="option.state">{{ option.state }}</small>
          </button>
          <p v-if="!scopeOptions.length" class="scope-feedback">没有匹配的物料</p>
          <p v-else-if="materials.more" class="scope-feedback">仅显示前 {{ lookupLimit }} 个结果，可按编码或名称缩小范围。</p>
        </div>
      </aside>

      <section class="config-list" :aria-label="`${definition.title}列表`">
        <div class="qms-toolbar config-toolbar">
          <div class="qms-toolbar__left config-filters">
            <el-input v-model="keyword" class="keyword-control" aria-label="关键词" placeholder="搜索编码 / 名称或关联信息"
              clearable @keyup.enter="search" @clear="search" />
            <el-select v-model="statusFilter" class="status-control" aria-label="状态" placeholder="全部状态"
              clearable @change="search">
              <el-option label="启用" value="true" />
              <el-option label="停用" value="false" />
            </el-select>
            <el-button @click="search">查询</el-button>
            <el-button @click="resetQuery">重置</el-button>
          </div>
          <div class="qms-toolbar__right config-actions">
            <TableColumnSettings :settings="columnSettings" />
            <el-button type="primary" :disabled="busy" @click="openEditor()">新增</el-button>
          </div>
        </div>

        <div class="config-table-wrap">
          <el-table v-loading="loading" :data="rows" class="qms-table" row-key="id" border stripe height="100%">
            <el-table-column v-for="column in visibleColumns" :key="column.key" :prop="column.key" :label="column.label"
              :width="column.width" :min-width="column.minWidth" :show-overflow-tooltip="column.key !== 'is_active'">
              <template #default="{ row }">
                <template v-if="column.key === 'is_active'">
                  <el-tooltip v-if="isOn(row.is_active) && row.is_effective === false"
                    content="本条记录已启用，但关联配置或主数据停用或未生效。">
                    <el-tag type="warning" size="small">间接停用</el-tag>
                  </el-tooltip>
                  <el-tag v-else :type="isOn(row.is_active) ? 'success' : 'info'" size="small">
                    {{ isOn(row.is_active) ? '启用' : '停用' }}
                  </el-tag>
                </template>
                <template v-else-if="column.field">{{ fieldText(column.field, row) }}</template>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="164" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" :disabled="busy" @click="openEditor(row)">编辑</el-button>
                <el-button link type="primary" :disabled="busy" @click="mutate(row, 'status')">
                  {{ isOn(row.is_active) ? '停用' : '启用' }}
                </el-button>
                <el-button link type="danger" :disabled="busy" @click="mutate(row, 'delete')">删除</el-button>
              </template>
            </el-table-column>
            <template #empty>
              <div v-if="listError" class="table-feedback" role="alert">
                {{ listError }} <el-button link type="primary" @click="load">重试</el-button>
              </div>
              <div v-else-if="!loading" class="table-feedback">
                {{ hasListFilters ? '当前条件下没有记录。' : '尚未维护该项配置。' }}
                <el-button v-if="hasListFilters" link type="primary" @click="clearAllFilters">清除筛选</el-button>
                <el-button v-else link type="primary" :disabled="busy" @click="openEditor()">新增</el-button>
              </div>
            </template>
          </el-table>
        </div>

        <div class="qms-pager config-pager">
          <el-pagination v-if="total > 0" :current-page="view.page" :page-size="view.pageSize" :total="total" :page-sizes="pageSizes"
            :pager-count="5" layout="total, sizes, prev, pager, next, jumper"
            @update:current-page="changePage" @update:page-size="changePageSize" />
        </div>
      </section>
    </div>

    <el-dialog v-model="editorVisible" :title="`${editingId === null ? '新增' : '编辑'}${definition.title}`"
      width="min(680px, calc(100% - 24px))" :close-on-click-modal="false" :show-close="!saving"
      :close-on-press-escape="!saving" destroy-on-close>
      <div class="config-editor">
        <el-alert v-if="editorError" :title="editorError" type="error" :closable="false" show-icon class="editor-alert">
          <el-button v-if="detailFailed && editingRow" link type="primary" @click="openEditor(editingRow)">重新加载详情</el-button>
        </el-alert>
        <el-skeleton v-if="detailLoading" :rows="4" animated />
        <el-form v-else-if="!detailFailed" ref="formRef" :model="form" :rules="rules" :disabled="saving"
          label-width="124px" class="editor-form" @submit.prevent="save">
          <el-form-item v-for="field in definition.fields" :key="field.key" :label="field.label" :prop="field.key"
            :error="fieldErrors[field.key]">
            <span v-if="field.readOnly" class="readonly-field">{{ readOnlyText(field) }}</span>
            <el-input v-else-if="field.kind === 'text' || field.kind === 'textarea'"
              :model-value="stringValue(form[field.key])" :type="field.kind === 'textarea' ? 'textarea' : 'text'"
              :rows="3" @update:model-value="setField(field, $event)" />
            <el-input v-else-if="field.kind === 'decimal'" :model-value="stringValue(form[field.key])"
              inputmode="decimal" maxlength="20" :disabled="form.value_type !== 'NUMERIC'"
              @update:model-value="setField(field, $event)" />
            <el-input-number v-else-if="field.kind === 'number'" :model-value="numberValue(form[field.key])"
              :step="field.step" :min="field.min" :max="field.max" @update:model-value="setField(field, $event ?? null)" />
            <el-switch v-else-if="field.kind === 'switch'" :model-value="isOn(form[field.key])"
              active-text="启用" inactive-text="停用" @update:model-value="setField(field, $event)" />
            <el-select v-else-if="field.kind === 'select'" :model-value="stringValue(form[field.key])" class="editor-select"
              :disabled="field.key === 'work_type' && Boolean(form.work_type) && editingRow?.work_type_locked === true"
              :clearable="field.key !== 'work_type' && !field.required"
              :placeholder="field.key === 'work_type' && editingId !== null ? '未归属（旧记录）' : `请选择${field.label}`"
              @update:model-value="setField(field, $event)">
              <el-option v-for="option in field.options" :key="option.value" :label="option.label" :value="option.value" />
            </el-select>
            <el-select v-else :model-value="lookupValue(form[field.key])" class="editor-select" filterable remote
              :remote-method="(term: string) => searchField(field, term)" :loading="lookups[field.key]?.loading"
              :no-data-text="lookups[field.key]?.error ? '加载失败，请重试' : '没有匹配的启用项'"
              :disabled="!!field.matchFields && !isId(form[field.matchFields.source])"
              :clearable="!field.required" :placeholder="lookupPlaceholder(field)"
              @focus="searchField(field, '')"
              @update:model-value="setField(field, $event === '' ? null : $event)">
              <el-option v-for="option in fieldOptions(field)" :key="option.value" :label="option.label"
                :value="option.value" :disabled="option.retained" />
            </el-select>
            <div v-if="field.key === 'code' && !fieldErrors.code" class="field-help" role="status">{{ codeHint }}</div>
            <div v-else-if="field.help" class="field-help">{{ field.help }}</div>
            <div v-if="field.kind === 'lookup' && lookups[field.key]?.error" class="field-help lookup-error" role="alert">
              {{ lookups[field.key].error }}
              <el-button link type="primary" @click="searchField(field, lookups[field.key].term)">重试</el-button>
            </div>
          </el-form-item>
        </el-form>
      </div>
      <template #footer>
        <el-button :disabled="saving" @click="editorVisible = false">取消</el-button>
        <el-button type="primary" :disabled="detailLoading || detailFailed" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
  <div v-else class="qms-page"><el-empty description="未找到此检验配置页面" /></div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { isAxiosError } from 'axios'
import request from '@/api/request'
import { configDefinitions, suggestInspectionCode, type ConfigDefinition, type ConfigField } from '@/api/inspectionConfig'
import TableColumnSettings from '@/components/TableColumnSettings.vue'
import { useTableColumns } from '@/composables/useTableColumns'
import { useUserStore } from '@/stores/user'

type Scalar = string | number | boolean | null
type Id = number | string
type ConfigRow = Record<string, unknown> & { id: Id }
type Option = { value: Id; label: string; retained?: boolean; state?: string; row?: ConfigRow }
type LookupState = { items: Option[]; loading: boolean; error: string; term: string; sequence: number; more: boolean }
type ViewQuery = { keyword: string; status: string; scope: string; page: number; pageSize: number }

const route = useRoute()
const router = useRouter()
const user = useUserStore()
const definition = computed(() => configDefinitions.find((item) => item.section === route.params.section && item.resource === route.params.resource))
const contextKey = computed(() => definition.value?.endpoint ?? '')
const materialField = computed(() => definition.value?.fields.find((field) => field.kind === 'lookup' && field.endpoint === '/md/materials/'))
const supportsCommonScope = computed(() => definition.value?.commonScope ?? !!(materialField.value && !materialField.value.required))
const pageSizes = [20, 30, 50, 100]
const lookupLimit = 30
const materialEndpoint = '/md/materials/'
const keyword = ref('')
const statusFilter = ref('')
const rows = ref<ConfigRow[]>([])
const total = ref(0)
const loading = ref(false)
const listError = ref('')
const mutating = ref(false)
const saving = ref(false)
const detailLoading = ref(false)
const busy = computed(() => mutating.value || saving.value || detailLoading.value)

const view = computed<ViewQuery>(() => {
  const { q, active, scope, page, pageSize } = route.query
  const size = Number(pageSize)
  const current = Number(page)
  const selected = definition.value?.materialScoped && typeof scope === 'string' && (
    /^\d+$/.test(scope) || (scope === 'common' && supportsCommonScope.value)
  ) ? scope : 'all'
  return {
    keyword: typeof q === 'string' ? q : '', status: active === 'true' || active === 'false' ? active : '',
    scope: selected, page: Number.isSafeInteger(current) && current > 0 ? current : 1,
    pageSize: pageSizes.includes(size) ? size : pageSizes[0],
  }
})
const hasListFilters = computed(() => !!(view.value.keyword || view.value.status || view.value.scope !== 'all'))
const columnSettings = useTableColumns({
  accountKey: () => user.user?.id,
  pageKey: () => contextKey.value,
  columns: computed(() => (definition.value?.fields ?? []).map((field) => ({
    key: field.key, label: field.key === 'is_active' ? '状态' : field.label, field,
    width: field.key === 'is_active' ? 104 : undefined,
    minWidth: field.kind === 'textarea' ? 172 : field.kind === 'lookup' ? 154 : 110,
  }))),
})
const { visibleColumns } = columnSettings

function applyView(patch: Partial<ViewQuery>, reloadIfSame = false) {
  const next = { ...view.value, ...patch }
  const query = {
    ...route.query, q: next.keyword || undefined, active: next.status || undefined,
    scope: next.scope === 'all' ? undefined : next.scope,
    page: next.page === 1 ? undefined : String(next.page),
    pageSize: next.pageSize === pageSizes[0] ? undefined : String(next.pageSize),
  }
  if (router.resolve({ path: route.path, query, hash: route.hash }).fullPath === route.fullPath) {
    if (reloadIfSame) void load()
  } else {
    void router.replace({ path: route.path, query, hash: route.hash })
  }
}
function search() { applyView({ page: 1, keyword: keyword.value.trim(), status: statusFilter.value || '' }, true) }
function resetQuery() { keyword.value = ''; statusFilter.value = ''; search() }
function clearAllFilters() {
  keyword.value = ''
  statusFilter.value = ''
  applyView({ page: 1, keyword: '', status: '', scope: 'all' })
}
function changePage(page: number) { if (!loading.value) applyView({ page }) }
function changePageSize(pageSize: number) { applyView({ page: 1, pageSize }) }
function selectScope(scope: string) { applyView({ scope, page: 1 }) }

function record(value: unknown): Record<string, unknown> | undefined {
  return value != null && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : undefined
}
function isId(value: unknown): value is Id { return typeof value === 'number' || (typeof value === 'string' && value !== '') }
function rowOf(value: unknown): ConfigRow | undefined {
  const row = record(value)
  return row && isId(row.id) ? row as ConfigRow : undefined
}
function messages(value: unknown): string[] {
  if (typeof value === 'string') return value.trim() ? [value] : []
  if (Array.isArray(value)) return value.flatMap(messages)
  return Object.values(record(value) ?? {}).flatMap(messages)
}
function errorPayload(error: unknown): unknown {
  return isAxiosError(error) ? error.response?.data : error instanceof ResponseError ? error.payload : undefined
}
function errorText(error: unknown, fallback: string): string {
  const payload = errorPayload(error)
  const body = record(payload)
  const explicit = messages(body?.msg ?? body?.message)
  if (explicit.length) return explicit.join('；')
  const summary = messages(body?.detail ?? body?.non_field_errors ?? body?.errors ?? body?.data ?? payload)
  return [...new Set(summary)].join('；') || fallback
}
class ResponseError extends Error {
  constructor(readonly payload: unknown) { super('配置接口请求失败') }
}
function unwrap(value: unknown): unknown {
  const body = record(value)
  if (!body || !('code' in body) || typeof body.code !== 'number') return value
  if (body.code !== 0) throw new ResponseError(body)
  return 'data' in body ? body.data : value
}
async function getPage(endpoint: string, params: Record<string, unknown>, allowArray = false) {
  const data = unwrap(await request.get<unknown, unknown>(endpoint, { params }))
  const body = record(data)
  const items = allowArray && Array.isArray(data) ? data : body?.records
  const count = Array.isArray(data) ? data.length : body?.total
  if (!Array.isArray(items) || typeof count !== 'number') throw new Error('无效的列表响应')
  return { records: items.flatMap((item) => { const row = rowOf(item); return row ? [row] : [] }), total: count }
}

let listSequence = 0
let disposed = false
function ownsContext(endpoint: string) { return !disposed && endpoint === contextKey.value }
async function load() {
  const endpoint = contextKey.value
  if (!endpoint) return
  const id = ++listSequence
  const { keyword, page, pageSize, status, scope } = view.value
  loading.value = true
  listError.value = ''
  try {
    const result = await getPage(endpoint, {
      page, pageSize, search: keyword || undefined, is_active: status || undefined,
      material: scope === 'all' ? undefined : scope === 'common' ? 'null' : scope,
    })
    if (id !== listSequence || !ownsContext(endpoint)) return
    rows.value = result.records
    total.value = result.total
  } catch (error) {
    if (id !== listSequence || !ownsContext(endpoint)) return
    if (page > 1 && isAxiosError(error) && error.response?.status === 404) {
      applyView({ page: 1 })
      return
    }
    rows.value = []
    total.value = 0
    listError.value = errorText(error, '加载列表失败，请重试。')
  } finally {
    if (id === listSequence && ownsContext(endpoint)) loading.value = false
  }
}

function stringValue(value: unknown) { return typeof value === 'string' || typeof value === 'number' ? String(value) : '' }
function scalar(value: unknown): Scalar {
  return value === null || ['string', 'number', 'boolean'].includes(typeof value) ? value as Scalar : null
}
function numberValue(value: unknown) {
  if (!isId(value)) return undefined
  const number = Number(value)
  return Number.isFinite(number) ? number : undefined
}
function lookupValue(value: unknown) { return isId(value) ? value : undefined }
function isOn(value: unknown) { return value === true || value === 'true' || value === 1 || value === '1' }
function shown(row: Record<string, unknown>, key?: string) { return key ? stringValue(row[key]).trim() : '' }
function formatOption(row: ConfigRow, field: Pick<ConfigField, 'optionLabel' | 'optionCode'>): Option {
  const name = shown(row, field.optionLabel) || shown(row, 'display_name') || shown(row, 'name')
  const code = shown(row, field.optionCode ?? 'code')
  const label = code && name && name !== code ? `${code} / ${name}` : name || code || `编号 ${row.id}`
  const state = row.status === 'DRAFT' ? '草稿'
    : row.status === 'DISABLED' || (row.is_active !== undefined && !isOn(row.is_active)) ? '停用' : undefined
  return { value: row.id, label, row, state }
}
function fieldText(field: ConfigField, row: Record<string, unknown>): string {
  const value = row[field.key]
  if (field.kind === 'lookup') {
    const name = shown(row, field.displayKey ?? `${field.key}_name`)
    if (name) return name
    if (field.key === materialField.value?.key && value == null && supportsCommonScope.value) return '通用'
    return isId(value) ? `编号 ${value}` : '—'
  }
  if (field.kind === 'switch') return value == null ? '—' : isOn(value) ? '是' : '否'
  if (field.kind === 'select') return shown(row, `${field.key}_label`) || field.options?.find((option) => option.value === value)?.label || stringValue(value) || '—'
  return stringValue(value) || '—'
}

const blankLookup = (): LookupState => ({ items: [], loading: false, error: '', term: '', sequence: 0, more: false })
const materialKeyword = ref('')
const materials = reactive(blankLookup())
const materialOptionsById = reactive(new Map<string, Option>())
const scopeOptions = computed(() => {
  const id = view.value.scope
  if (id === 'all' || id === 'common' || materials.items.some((item) => String(item.value) === id)) return materials.items
  return [materialOptionsById.get(id) ?? { value: id, label: `物料编号 ${id}` }, ...materials.items]
})
let materialTimer: ReturnType<typeof setTimeout> | undefined
async function searchMaterials() {
  if (!definition.value?.materialScoped) return
  const endpoint = contextKey.value
  const sequence = ++materials.sequence
  const term = materialKeyword.value.trim()
  materials.loading = true
  materials.error = ''
  try {
    const result = await getPage(materialEndpoint, { search: term || undefined, page: 1, pageSize: lookupLimit })
    if (sequence !== materials.sequence || !ownsContext(endpoint)) return
    materials.items = result.records.map((row) => formatOption(row, {}))
    materials.items.forEach((option) => materialOptionsById.set(String(option.value), option))
    materials.more = result.total > result.records.length
  } catch (error) {
    if (sequence !== materials.sequence || !ownsContext(endpoint)) return
    materials.items = []
    materials.more = false
    materials.error = errorText(error, '加载物料失败。')
  } finally {
    if (sequence === materials.sequence && ownsContext(endpoint)) materials.loading = false
  }
}
watch(materialKeyword, () => {
  clearTimeout(materialTimer)
  materials.sequence++
  materialTimer = setTimeout(searchMaterials, 250)
})
watch([contextKey, () => view.value.scope], async ([endpoint, scope]) => {
  if (!endpoint || scope === 'all' || scope === 'common' || materialOptionsById.has(scope)) return
  try {
    const row = rowOf(unwrap(await request.get<unknown, unknown>(`${materialEndpoint}${encodeURIComponent(scope)}/`)))
    if (row && ownsContext(endpoint)) materialOptionsById.set(scope, formatOption(row, {}))
  } catch { /* Fallback shown in the scope list is the material ID. */ }
}, { immediate: true })

const editorVisible = ref(false)
const editingId = ref<Id | null>(null)
const editingRow = ref<ConfigRow>()
const detailFailed = ref(false)
const formRef = ref<FormInstance>()
const form = reactive<Record<string, Scalar>>({})
const baseline = reactive<Record<string, Scalar>>({})
const sourceRow = ref<Record<string, unknown>>({})
const lookups = reactive<Record<string, LookupState>>({})
const selectedOptions = reactive<Record<string, Option>>({})
const fieldErrors = reactive<Record<string, string>>({})
const editorError = ref('')
const codeSuggestion = ref<'idle' | 'loading' | 'ready' | 'failed'>('idle')
const codeTouched = ref(false)
const codeHint = computed(() => {
  if (editingId.value !== null) return '可修改现有编码。'
  if (codeSuggestion.value === 'failed') return '暂未取得建议编码，可手工填写或留空由系统生成。'
  if (codeTouched.value) return '可手工填写，留空由系统生成。'
  if (codeSuggestion.value === 'loading') return '正在获取建议编码，也可手工填写。'
  return '建议编码可修改，留空由系统生成。'
})
let editorSequence = 0

async function prefillCode(config: ConfigDefinition, sequence: number) {
  const current = () => sequence === editorSequence && ownsContext(config.endpoint)
    && editorVisible.value && editingId.value === null
  codeSuggestion.value = 'loading'
  try {
    const code = await suggestInspectionCode(config)
    if (!current()) return
    codeSuggestion.value = 'ready'
    // Do not replace user input, including a code the user typed and then cleared.
    if (!codeTouched.value && !saving.value && !fieldErrors.code && !stringValue(form.code).trim()) form.code = code
  } catch {
    if (current()) codeSuggestion.value = 'failed'
  }
}

function emptyFields(target: Record<string, unknown>) { Object.keys(target).forEach((key) => delete target[key]) }
function normalized(field: ConfigField, value: unknown): Scalar {
  if (field.kind === 'switch') return isOn(value)
  if (field.kind === 'lookup') return lookupValue(value) ?? null
  if (field.kind === 'number') return numberValue(value) ?? null
  return stringValue(value)
}
function initialValues(row?: ConfigRow) {
  emptyFields(form)
  emptyFields(baseline)
  emptyFields(lookups)
  emptyFields(selectedOptions)
  sourceRow.value = row ?? {}
  for (const field of definition.value?.fields ?? []) {
    const value = normalized(field, row && field.key in row ? row[field.key] : field.default)
    const scope = view.value.scope
    const selectedMaterial = !row && !field.readOnly && field.key === materialField.value?.key
      && scope !== 'all' && scope !== 'common' ? Number(scope) : undefined
    form[field.key] = selectedMaterial ?? value
    baseline[field.key] = value
    if (field.kind !== 'lookup' || !isId(form[field.key])) continue
    if (selectedMaterial !== undefined) {
      const option = materialOptionsById.get(scope)
      // The tree may include historical materials; those cannot prefill a new relationship.
      if (option?.row?.status === 'ENABLED') selectedOptions[field.key] = option
      else form[field.key] = null
    } else if (row) {
      const key = form[field.key] as Id
      const label = fieldText(field, row)
      const code = shown(row, `${field.key}_code`)
      selectedOptions[field.key] = {
        value: key, label: code && code !== label ? `${code} / ${label}` : label,
        retained: true,
      }
    }
  }
}
async function openEditor(row?: ConfigRow) {
  const config = definition.value
  if (!config || saving.value || mutating.value) return
  const endpoint = config.endpoint
  const sequence = ++editorSequence
  codeTouched.value = false
  codeSuggestion.value = 'idle'
  editorError.value = ''
  emptyFields(fieldErrors)
  editingId.value = row?.id ?? null
  editingRow.value = row
  detailFailed.value = false
  detailLoading.value = !!row
  editorVisible.value = true
  initialValues(row)
  if (!row) {
    void prefillCode(config, sequence)
    return
  }
  try {
    const detail = rowOf(unwrap(await request.get<unknown, unknown>(detailUrl(endpoint, row.id))))
    if (!detail) throw new Error('无效的详情响应')
    if (sequence === editorSequence && ownsContext(endpoint)) initialValues({ ...row, ...detail })
  } catch (error) {
    if (sequence !== editorSequence || !ownsContext(endpoint)) return
    detailFailed.value = true
    editorError.value = errorText(error, '加载详情失败，暂不能编辑。')
  } finally {
    if (sequence === editorSequence && ownsContext(endpoint)) detailLoading.value = false
  }
}
function setField(field: ConfigField, value: unknown) {
  if (field.key === 'code') codeTouched.value = true
  const next = scalar(value)
  if (field.kind === 'lookup' && next !== form[field.key]) {
    const option = lookups[field.key]?.items.find((item) => item.value === next)
    if (option) selectedOptions[field.key] = option
    else delete selectedOptions[field.key]
  }
  const changed = form[field.key] !== next
  form[field.key] = next
  if (changed) for (const dependent of definition.value?.fields ?? []) {
    if (dependent.matchFields?.source !== field.key) continue
    const state = lookups[dependent.key]
    if (state) state.sequence++
    delete lookups[dependent.key]
    delete selectedOptions[dependent.key]
    delete fieldErrors[dependent.key]
    form[dependent.key] = null
    formRef.value?.clearValidate(dependent.key)
  }
  delete fieldErrors[field.key]
  editorError.value = ''
}
function readOnlyText(field: ConfigField) {
  const source = field.derivedFrom
  if (source && form[source.field] !== baseline[source.field]) {
    return shown(selectedOptions[source.field]?.row ?? {}, source.key) || (field.key === 'material' && selectedOptions[source.field]?.row?.material === null ? '通用' : '—')
  }
  return fieldText(field, sourceRow.value)
}
function fieldOptions(field: ConfigField): Option[] {
  const items = lookups[field.key]?.items ?? []
  const value = form[field.key]
  const selected = selectedOptions[field.key]
  if (!isId(value) || items.some((item) => item.value === value)) return items
  return [selected ?? { value, label: `编号 ${value}`, retained: true }, ...items]
}
function selectable(row: ConfigRow, filters: Record<string, string>) {
  if (row.is_effective === false) return false
  if (row.is_active !== undefined && !isOn(row.is_active)) return false
  if (row.status !== undefined && filters.status && row.status !== filters.status) return false
  return row.status !== 'DRAFT' && row.status !== 'DISABLED'
}
function lookupPlaceholder(field: ConfigField) {
  const source = field.matchFields?.source
  const parent = definition.value?.fields.find((item) => item.key === source)
  return source && !isId(form[source]) ? `请先选择${parent?.label ?? '上游配置'}` : `搜索${field.label}`
}
async function lookupMatchParams(field: ConfigField): Promise<Record<string, unknown>> {
  const match = field.matchFields
  if (!match) return field.scopeFiltered && view.value.scope !== 'all'
    ? { material: view.value.scope === 'common' ? 'null' : view.value.scope } : {}
  const value = form[match.source]
  const source = definition.value?.fields.find((item) => item.key === match.source)
  if (!source?.endpoint || !isId(value)) throw new Error('缺少上游配置')
  const stored = selectedOptions[match.source]?.row
  const row = stored ?? rowOf(unwrap(await request.get<unknown, unknown>(detailUrl(source.endpoint, value))))
  if (!row || match.keys.some((key) => !(key in row))) throw new Error('上游配置缺少关联字段')
  if (form[match.source] === value && selectedOptions[match.source]) selectedOptions[match.source].row = row
  return Object.fromEntries(match.keys.map((key) => [key, row[key] == null && key === 'material' ? 'null' : row[key]]))
}
async function searchField(field: ConfigField, term: string) {
  if (!field.endpoint || !editorVisible.value) return
  const endpoint = contextKey.value
  const owner = editorSequence
  if (!lookups[field.key]) lookups[field.key] = blankLookup()
  const state = lookups[field.key]
  const sequence = ++state.sequence
  const filters = field.filter ?? { is_active: 'true' }
  state.term = term.trim()
  state.loading = true
  state.error = ''
  state.items = []
  try {
    const matching = await lookupMatchParams(field)
    if (owner !== editorSequence || sequence !== state.sequence || !ownsContext(endpoint)) return
    const result = await getPage(field.endpoint, {
      ...filters, ...matching, page: 1, pageSize: lookupLimit, search: state.term || undefined,
    }, true)
    if (owner !== editorSequence || sequence !== state.sequence || !ownsContext(endpoint)) return
    state.items = result.records.filter((row) => selectable(row, filters)).map((row) => formatOption(row, field))
  } catch (error) {
    if (owner !== editorSequence || sequence !== state.sequence || !ownsContext(endpoint)) return
    state.error = errorText(error, `加载${field.label}失败。`)
  } finally {
    if (owner === editorSequence && sequence === state.sequence && ownsContext(endpoint)) state.loading = false
  }
}
const rules = computed<FormRules>(() => Object.fromEntries((definition.value?.fields ?? [])
  .filter((field) => !field.readOnly)
  .map((field) => [field.key, [{
    required: field.required,
    trigger: field.kind === 'text' || field.kind === 'textarea' ? 'blur' : 'change',
    validator: (_: unknown, value: Scalar, done: (error?: Error) => void) => {
      const missing = value == null || (typeof value === 'string' && !value.trim())
      if (missing && field.key === 'code' && editingId.value !== null && stringValue(baseline.code).trim()) {
        return done(new Error('已有编码不能清空，请填写新编码或保留原编码。'))
      }
      if (missing && field.key === 'work_type' && editingId.value === null) return done(new Error('请选择所属检验作业'))
      if (missing) return done(field.required ? new Error(`请${['select', 'lookup'].includes(field.kind) ? '选择' : '填写'}${field.label}`) : undefined)
      if (field.kind === 'decimal' && form.value_type === 'NUMERIC' && !/^[+-]?\d{1,12}(?:\.\d{1,6})?$/.test(String(value).trim())) {
        return done(new Error('请输入最多 12 位整数、6 位小数的数值。'))
      }
      if (field.kind === 'number') {
        if (typeof value !== 'number' || !Number.isFinite(value)) return done(new Error('请输入有效数字'))
        if (field.min !== undefined && value < field.min) return done(new Error(`不能小于 ${field.min}`))
        if (field.max !== undefined && value > field.max) return done(new Error(`不能大于 ${field.max}`))
        if (field.step && field.step > 0) {
          const multiples = (value - (field.min ?? 0)) / field.step
          if (Math.abs(multiples - Math.round(multiples)) > 1e-7) return done(new Error(`请按 ${field.step} 的步长填写`))
        }
      }
      if (field.kind === 'select' && value !== baseline[field.key] && !field.options?.some((option) => option.value === value)) {
        return done(new Error('请选择已有选项'))
      }
      done()
    },
  }]])))

function detailUrl(endpoint: string, id: Id) { return `${endpoint}${encodeURIComponent(String(id))}/` }
function setSaveErrors(error: unknown) {
  const data = record(errorPayload(error))
  const fields = record(data?.errors) ?? record(data?.data) ?? data
  let hasFieldErrors = false
  for (const field of definition.value?.fields ?? []) {
    const issues = messages(fields?.[field.key])
    if (issues.length) {
      fieldErrors[field.key] = issues.join('；')
      hasFieldErrors = true
    }
  }
  editorError.value = hasFieldErrors
    ? messages(fields?.non_field_errors ?? data?.msg ?? data?.detail).join('；') || '请修正标注的字段后再保存。'
    : errorText(error, '保存失败，请重试。')
}
async function save() {
  const endpoint = contextKey.value
  const config = definition.value
  if (!config || !formRef.value || busy.value || detailFailed.value) return
  const edit = editingId.value
  const owner = editorSequence
  saving.value = true
  editorError.value = ''
  emptyFields(fieldErrors)
  try {
    if (!await formRef.value.validate().catch(() => false)) return
    if (!ownsContext(endpoint) || owner !== editorSequence) return
    const scaled = (value: Scalar | undefined) => {
      const raw = String(value ?? '').trim()
      const [whole, part = ''] = raw.replace(/^[+-]/, '').split('.')
      return raw && whole ? (raw.startsWith('-') ? -1n : 1n) * BigInt(whole + part.padEnd(6, '0')) : null
    }
    const lower = form.value_type === 'NUMERIC' ? scaled(form.lower_limit) : null
    const upper = form.value_type === 'NUMERIC' ? scaled(form.upper_limit) : null
    if (lower !== null && upper !== null && lower > upper) {
      fieldErrors.upper_limit = '上限不能低于下限。'
      return
    }
    // PATCH only changed fields so an existing inactive reference is not submitted as a new choice.
    const payload: Record<string, Scalar> = {}
    for (const field of config.fields) {
      if (field.readOnly) continue
      const raw = form[field.key]
      const value = field.kind === 'decimal'
        ? (form.value_type === 'NUMERIC' ? String(raw ?? '').trim() || null : null)
        : typeof raw === 'string' && (field.kind === 'text' || field.kind === 'textarea') ? raw.trim() : raw
      if (field.key === 'code' && !value) continue // New records without a code are numbered on save.
      if (edit === null || value !== baseline[field.key]) payload[field.key] = value
    }
    if (edit !== null && !Object.keys(payload).length) {
      editorVisible.value = false
      return
    }
    unwrap(edit === null
      ? await request.post<unknown, unknown>(endpoint, payload)
      : await request.patch<unknown, unknown>(detailUrl(endpoint, edit), payload))
    if (!ownsContext(endpoint) || owner !== editorSequence) return
    ElMessage.success('已保存')
    editorVisible.value = false
    applyView({ page: 1 }, true)
  } catch (error) {
    if (ownsContext(endpoint) && owner === editorSequence) setSaveErrors(error)
  } finally {
    saving.value = false
  }
}
async function mutate(row: ConfigRow, mode: 'status' | 'delete') {
  const endpoint = contextKey.value
  const config = definition.value
  if (!config || busy.value) return
  mutating.value = true
  const active = isOn(row.is_active)
  const action = mode === 'delete' ? '删除' : active ? '停用' : '启用'
  const name = shown(row, 'display_name') || shown(row, 'name') || shown(row, 'code') || `编号 ${row.id}`
  try {
    const confirmed = await ElMessageBox.confirm(
      mode === 'delete' ? `确认删除「${name}」？删除后无法恢复。`
        : `确认${action}「${name}」？${active ? '停用后不可用于新增关联。' : ''}`,
      `${action}确认`, { type: mode === 'delete' || active ? 'warning' : 'info', confirmButtonText: action, cancelButtonText: '取消' },
    ).then(() => true, () => false)
    if (!confirmed || !ownsContext(endpoint)) return
    const url = detailUrl(endpoint, row.id)
    unwrap(mode === 'delete' ? await request.delete<unknown, unknown>(url)
      : await request.patch<unknown, unknown>(url, { is_active: !active }))
    if (!ownsContext(endpoint)) return
    ElMessage.success(`已${action}`)
    const mayDisappear = mode === 'delete' || !!view.value.status
    if (mayDisappear && rows.value.length === 1 && rows.value[0].id === row.id && view.value.page > 1) {
      applyView({ page: view.value.page - 1 })
    } else await load()
  } catch (error) {
    if (ownsContext(endpoint)) ElMessage.error(errorText(error, `${action}失败，请重试。`))
  } finally {
    mutating.value = false
  }
}

watch(contextKey, () => {
  listSequence++
  rows.value = []
  total.value = 0
  loading.value = false
  listError.value = ''
  editorVisible.value = false
  editorSequence++
  detailLoading.value = false
  clearTimeout(materialTimer)
  materialKeyword.value = ''
  Object.assign(materials, blankLookup(), { sequence: materials.sequence + 1 })
  if (definition.value?.materialScoped) void searchMaterials()
}, { immediate: true })
watch([contextKey, () => view.value.keyword, () => view.value.status, () => view.value.scope, () => view.value.page, () => view.value.pageSize], () => {
  keyword.value = view.value.keyword
  statusFilter.value = view.value.status
  void load()
}, { immediate: true })
watch(editorVisible, (visible) => {
  if (!visible) {
    editorSequence++
    detailLoading.value = false
  }
})
onBeforeUnmount(() => { disposed = true; clearTimeout(materialTimer) })
</script>

<style scoped>
/* Hallmark · shape: app screen · genre: modern-minimal · theme: QMS MES reference · signature: material scope beside the configuration table · v2.0.0 */
/* Hallmark · pre-emit critique: P3 H4 E4 S4 R5 V3 · weakest: V, reusing the familiar QMS workbench keeps the configuration tools consistent. */
.config-page { --space-1: 4px; --space-2: 8px; --space-3: 12px; --space-4: 16px; --space-5: 20px; min-width: 0; }
.config-heading { padding: var(--space-3) var(--space-5); border-bottom: 1px solid var(--el-border-color-light); }
.config-heading h1 { margin: 0; font-size: var(--el-font-size-large); overflow-wrap: break-word; text-wrap: balance; min-width: 0; }
.config-heading p { margin: var(--space-1) 0 0; color: var(--el-text-color-secondary); font-size: var(--el-font-size-small); }
.config-workspace { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr); }
.config-workspace.has-scope { grid-template-columns: 216px minmax(0, 1fr); }
.material-scope { min-height: 0; display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3);
  border-right: 1px solid var(--el-border-color-light); background: var(--el-fill-color-lighter); }
.material-scope h2 { margin: 0; min-width: 0; overflow-wrap: break-word; font-size: var(--el-font-size-base); }
.scope-roots { display: grid; gap: var(--space-1); padding-bottom: var(--space-2); border-bottom: 1px solid var(--el-border-color-light); }
.scope-materials { overflow: auto; min-height: 0; display: flex; flex-direction: column; gap: var(--space-1); }
.scope-label, .scope-feedback, .scope-option small, .field-help { font-size: var(--el-font-size-small); color: var(--el-text-color-secondary); }
.scope-option { display: flex; flex-direction: column; flex-shrink: 0; align-items: flex-start; width: 100%; min-height: 32px;
  padding: var(--space-1) var(--space-2); border: 1px solid transparent; border-radius: var(--el-border-radius-base); text-align: left;
  font: inherit; line-height: 1.45; overflow-wrap: break-word; color: var(--el-text-color-primary); background: transparent; cursor: pointer; }
.scope-option-label { max-width: 100%; white-space: nowrap; text-overflow: ellipsis; overflow: clip; }
.scope-option:hover { background: var(--el-fill-color-light); }
.scope-option:active { background: var(--el-color-primary-light-8); }
.scope-option[aria-pressed='true'] { background: var(--el-color-primary-light-9); border-color: var(--el-color-primary-light-7); font-weight: 600; }
.config-page :deep(button:disabled), .config-editor :deep(button:disabled) { cursor: not-allowed; opacity: 0.55; }
.config-page :focus-visible, .config-editor :focus-visible { outline: 2px solid var(--el-color-primary-dark-2); outline-offset: -2px; }
.config-list { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
.config-toolbar { height: auto; min-height: 54px; padding: var(--space-2) var(--space-3); flex-wrap: wrap; }
.config-filters, .config-actions { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2); }
.config-filters :deep(.el-button + .el-button), .config-actions :deep(.el-button + .el-button) { margin-left: 0; }
.keyword-control { width: 216px; }
.status-control { width: 112px; }
.config-table-wrap { flex: 1; min-height: 0; min-width: 0; }
.table-feedback { line-height: 1.5; padding: var(--space-3); white-space: normal; }
.config-pager { padding: 0 var(--space-3); overflow: auto; }
.config-editor { max-height: 61dvh; overflow-y: auto; padding: var(--space-1); }
.editor-select { width: 100%; }
.editor-alert { margin-bottom: var(--space-3); }
.field-help { flex-basis: 100%; line-height: 1.4; margin-top: var(--space-1); }
.lookup-error { color: var(--el-text-color-primary); }
.readonly-field { overflow-wrap: break-word; }
@media (max-width: 760px) {
  .config-workspace.has-scope { grid-template-columns: minmax(0, 1fr); grid-template-rows: auto minmax(0, 1fr); }
  .material-scope { border-right: 0; border-bottom: 1px solid var(--el-border-color-light); }
  .scope-roots { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .scope-materials { max-height: 120px; }
  .config-pager { justify-content: flex-start; }
}
@media (prefers-reduced-motion: reduce) {
  .config-page :deep(.el-skeleton__item) { animation: none; }
}
</style>
