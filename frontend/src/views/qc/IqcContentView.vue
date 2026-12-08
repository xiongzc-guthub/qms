<template>
  <div class="qms-page iqc-page">
    <aside class="material-pane" aria-labelledby="iqc-material-title">
      <h2 id="iqc-material-title">产品物料</h2>
      <el-input v-model="materialSearch" aria-label="搜索产品物料" placeholder="物料编码 / 名称" clearable />
      <div class="material-root">
        <button v-for="root in materialRoots" :key="root.scope" type="button" class="material-option"
          :aria-pressed="scope === root.scope" @click="setScope(root.scope)">{{ root.name }}</button>
      </div>
      <div class="material-list" :aria-busy="materials.loading">
        <el-skeleton v-if="materials.loading && !materials.rows.length" :rows="3" />
        <button v-for="material in sidebarMaterials" :key="material.id" type="button" class="material-option"
          :aria-pressed="scope === material.id" :title="labelOf(material, 'material')" @click="setScope(material.id)">
          <span class="material-label">{{ labelOf(material, 'material') }}</span>
          <small v-if="material.status !== 'ENABLED'">{{ material.status === 'DISABLED' ? '停用' : '未启用' }}</small>
        </button>
        <div v-if="materials.error" class="panel-feedback" role="alert">
          {{ materials.error }} <el-button link type="primary" @click="loadMaterials(materials.page > 0)">重试</el-button>
        </div>
        <div v-else-if="!materials.loading && !materials.rows.length" class="panel-feedback">没有匹配的物料。可更换关键词。</div>
        <el-button v-else-if="materials.rows.length < materials.total" class="more-materials" :loading="materials.loading"
          @click="loadMaterials(true)">加载更多物料</el-button>
      </div>
    </aside>

    <main class="iqc-tables" aria-label="来料检验内容配置">
      <section v-for="panel in panels" :key="panel.kind" class="iqc-panel" :aria-labelledby="`iqc-${panel.kind}-title`">
        <div class="panel-title">
          <h2 :id="`iqc-${panel.kind}-title`">{{ panel.title }}</h2>
          <span class="panel-context" :title="contextLabel(panel.kind)">{{ contextLabel(panel.kind) }}</span>
        </div>
        <div class="qms-toolbar panel-toolbar">
          <div class="toolbar-filters">
            <el-input v-model="panel.state.keyword" class="keyword-control" :aria-label="`${panel.title}关键词`"
              :disabled="panel.kind === 'item' && !selectedGroup" :placeholder="panel.placeholder" clearable
              @keyup.enter="applySearch(panel.kind)" @clear="applySearch(panel.kind)" />
            <el-select v-model="panel.state.status" class="status-control" :aria-label="`${panel.title}启停状态`"
              :disabled="panel.kind === 'item' && !selectedGroup" placeholder="全部状态" clearable @change="applySearch(panel.kind)">
              <el-option label="启用" value="true" /><el-option label="停用" value="false" />
            </el-select>
            <el-button :disabled="panel.kind === 'item' && !selectedGroup" @click="applySearch(panel.kind)">查询</el-button>
            <el-button :disabled="panel.kind === 'item' && !selectedGroup" @click="resetSearch(panel.kind)">重置</el-button>
          </div>
          <div class="qms-toolbar__right toolbar-actions">
            <TableColumnSettings :settings="panel.settings" />
            <el-button type="primary" :disabled="busy || !canCreate(panel.kind)"
              @click="openEditor(panel.kind)">新增{{ panel.shortTitle }}</el-button>
          </div>
        </div>

        <div class="table-body">
          <el-table v-loading="panel.state.loading" :data="panel.state.rows" class="qms-table" row-key="id" border stripe
            height="100%" :row-class-name="panel.kind === 'group' ? groupRowClass : undefined"
            @row-click="(row: DataRow) => panel.kind === 'group' && chooseGroup(row)">
            <el-table-column v-if="panel.kind === 'group'" label="选择" width="62" fixed="left" align="center">
              <template #default="{ row, $index }">
                <el-button link type="primary" :aria-current="row.id === selectedGroup?.id ? 'true' : undefined"
                  :aria-label="`查看${row.category_name} / ${row.check_method_name}的点检项目`" @click.stop="chooseGroup(row)">
                  {{ (panel.state.page - 1) * panel.state.size + $index + 1 }}
                </el-button>
              </template>
            </el-table-column>
            <el-table-column v-for="column in panel.columns" :key="column.key" :prop="column.key" :label="column.label"
              :width="column.width" :min-width="column.minWidth" :show-overflow-tooltip="!column.flag">
              <template #default="{ row }">
                <el-tag v-if="column.key === 'is_active'" :type="row.is_active ? 'success' : 'info'" size="small">
                  {{ row.is_active ? '启用' : '停用' }}
                </el-tag>
                <el-tag v-else-if="column.flag && row[column.key] === true" type="primary" effect="plain" size="small">
                  {{ column.flag }}
                </el-tag>
                <template v-else>{{ cellText(row, column.key) }}</template>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="170" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" :disabled="busy" @click.stop="openEditor(panel.kind, row)">编辑</el-button>
                <el-button link type="primary" :disabled="busy" @click.stop="mutate(panel.kind, row, 'status')">
                  {{ row.is_active ? '停用' : '启用' }}
                </el-button>
                <el-button link type="danger" :disabled="busy" @click.stop="mutate(panel.kind, row, 'delete')">删除</el-button>
              </template>
            </el-table-column>
            <template #empty>
              <div v-if="panel.state.error" class="panel-feedback" role="alert">
                {{ panel.state.error }} <el-button link type="primary" @click="load(panel.kind)">重试</el-button>
              </div>
              <div v-else-if="!panel.state.loading" class="panel-feedback">
                <template v-if="panel.kind === 'item' && !selectedGroup">请先在上表选择一条检查配置。</template>
                <template v-else-if="panel.state.applied || panel.state.status">
                  没有匹配的记录。 <el-button link type="primary" @click="resetSearch(panel.kind)">清除筛选</el-button>
                </template>
                <template v-else-if="!canCreate(panel.kind)">{{ createRestriction(panel.kind) }}</template>
                <template v-else>
                  {{ panel.kind === 'group' ? '当前范围尚未维护检查配置。' : '当前配置尚未维护点检项目。' }}
                  <el-button link type="primary" :disabled="busy" @click="openEditor(panel.kind)">新增</el-button>
                </template>
              </div>
            </template>
          </el-table>
        </div>
        <div class="qms-pager panel-pager">
          <el-pagination :current-page="panel.state.page" :page-size="panel.state.size" :total="panel.state.total"
            :page-sizes="pageSizes" :pager-count="5" :aria-label="`${panel.title}分页`"
            :disabled="panel.state.loading || (panel.kind === 'item' && !selectedGroup)" layout="total, sizes, prev, pager, next"
            @update:current-page="(page: number) => changePage(panel.kind, page)"
            @update:page-size="(size: number) => changeSize(panel.kind, size)" />
        </div>
      </section>
    </main>

    <el-dialog v-model="editor.visible" :title="editorTitle" width="min(660px, calc(100% - 24px))"
      :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving" destroy-on-close>
      <div class="iqc-editor">
        <el-alert v-if="editor.error" :title="editor.error" type="error" show-icon :closable="false" class="editor-alert" />
        <el-form :model="editor.form" label-width="112px" :disabled="saving" @submit.prevent="save">
          <el-form-item label="编码" prop="code" :error="fieldErrors.code">
            <el-input :model-value="editor.form.code" @update:model-value="setCode" />
            <div v-if="!fieldErrors.code" class="field-help" role="status">{{ codeHint }}</div>
          </el-form-item>
          <el-form-item v-if="editor.kind === 'item'" label="所属检查配置" :error="fieldErrors.group">
            <span>{{ groupLabel(editor.parent) }}</span>
          </el-form-item>
          <el-form-item v-for="field in editorLookups" :key="field" :label="lookupDefs[field].label" :prop="field"
            :required="field !== 'material'" :error="fieldErrors[field]">
            <el-select :model-value="editor.form[field]" class="lookup-select" remote filterable
              :clearable="field === 'material'" :loading="lookups[field].loading"
              :no-data-text="lookups[field].error ? '加载失败，请重试' : '没有匹配的启用项'"
              :placeholder="`搜索${lookupDefs[field].label}`" :remote-method="(term: string) => searchLookup(field, term)"
              @focus="searchLookup(field, '')" @update:model-value="(value: unknown) => setLookup(field, value)">
              <el-option v-for="option in lookupOptions(field)" :key="option.id" :value="option.id" :label="option.label"
                :disabled="option.retained" />
            </el-select>
            <div v-if="field === 'material'" class="field-help">留空表示通用，不指定物料。</div>
            <div v-if="lookups[field].error" role="alert" class="field-help">
              {{ lookups[field].error }} <el-button link type="primary" @click="searchLookup(field, lookups[field].term)">重试</el-button>
            </div>
          </el-form-item>
          <template v-if="editor.kind === 'group'">
            <el-form-item label="是否必检" prop="is_required" :error="fieldErrors.is_required">
              <el-switch v-model="editor.form.is_required" active-text="必检" inactive-text="非必检" @change="clearError('is_required')" />
              <div class="field-help">用于本条检查配置，与下表明细的「关键项」标识不同。</div>
            </el-form-item>
            <el-form-item label="备注" prop="remark" :error="fieldErrors.remark">
              <el-input v-model="editor.form.remark" type="textarea" :rows="2" @input="clearError('remark')" />
            </el-form-item>
          </template>
          <template v-else>
            <el-form-item label="点检项目" prop="item_name" required :error="fieldErrors.item_name">
              <el-input v-model="editor.form.item_name" :maxlength="128" @input="clearError('item_name')" />
            </el-form-item>
            <el-form-item label="判定方式" prop="value_type" required :error="fieldErrors.value_type">
              <el-select v-model="editor.form.value_type" class="lookup-select" @change="changeValueType">
                <el-option v-for="option in valueTypes" :key="option.value" :value="option.value" :label="option.label" />
              </el-select>
            </el-form-item>
            <el-form-item label="检测工具" prop="tool" :error="fieldErrors.tool">
              <el-input v-model="editor.form.tool" :maxlength="64" @input="clearError('tool')" />
            </el-form-item>
            <el-form-item label="标准" prop="standard" :error="fieldErrors.standard">
              <el-input v-model="editor.form.standard" type="textarea" :rows="2" :maxlength="255" @input="clearError('standard')" />
              <div v-if="editor.form.inspection_requirement.trim()" class="field-help">当前旧检验要求优先于此标准。</div>
            </el-form-item>
            <template v-if="editor.form.value_type === 'NUMERIC'">
              <el-form-item label="上限" prop="upper_limit" :error="fieldErrors.upper_limit">
                <el-input v-model="editor.form.upper_limit" inputmode="decimal" placeholder="如 12.345678" @input="clearLimitsError" />
              </el-form-item>
              <el-form-item label="下限" prop="lower_limit" :error="fieldErrors.lower_limit">
                <el-input v-model="editor.form.lower_limit" inputmode="decimal" placeholder="如 -0.25" @input="clearLimitsError" />
                <div class="field-help">上下限可分别留空；整数最多 12 位，小数最多 6 位。</div>
              </el-form-item>
            </template>
            <el-form-item label="单位" prop="unit" :error="fieldErrors.unit">
              <el-input v-model="editor.form.unit" :maxlength="16" @input="clearError('unit')" />
            </el-form-item>
            <el-form-item label="关键项" prop="is_key" :error="fieldErrors.is_key">
              <el-switch v-model="editor.form.is_key" active-text="是" inactive-text="否" @change="clearError('is_key')" />
              <div class="field-help">仅标记当前明细，不改变上层配置的「是否必检」。</div>
            </el-form-item>
            <el-form-item v-if="editor.baseline.inspection_requirement.trim()" label="旧检验要求" prop="inspection_requirement" :error="fieldErrors.inspection_requirement">
              <el-input v-model="editor.form.inspection_requirement" type="textarea" :rows="2" @input="clearError('inspection_requirement')" />
              <div class="field-help">这是历史保留的覆写值，优先于「标准」；清空后改用「标准」。</div>
            </el-form-item>
            <el-form-item label="启用时间" prop="enabled_at" :error="fieldErrors.enabled_at">
              <el-date-picker v-model="editor.form.enabled_at" type="datetime" placeholder="选择日期和时间" @change="clearError('enabled_at')" />
              <div class="field-help">按浏览器本地时间记录，不会自动切换启停状态。</div>
            </el-form-item>
          </template>
          <el-form-item label="启停状态" prop="is_active" :error="fieldErrors.is_active">
            <el-switch v-model="editor.form.is_active" active-text="启用" inactive-text="停用" @change="clearError('is_active')" />
          </el-form-item>
        </el-form>
      </div>
      <template #footer>
        <el-button :disabled="saving" @click="editor.visible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { isAxiosError } from 'axios'
import request from '@/api/request'
import { suggestInspectionCode } from '@/api/inspectionConfig'
import TableColumnSettings from '@/components/TableColumnSettings.vue'
import { useTableColumns, type TableColumnDefinition } from '@/composables/useTableColumns'
import { useUserStore } from '@/stores/user'

type Kind = 'group' | 'item'
type Scope = 'all' | 'common' | number
type LookupKey = 'material' | 'category' | 'check_method'
type LimitKey = 'upper_limit' | 'lower_limit'
type DataRow = Record<string, unknown> & { id: number; code?: string; name?: string; is_active?: boolean; status?: string }
type Option = { id: number; label: string; row?: DataRow; retained?: boolean }
type PageState = ReturnType<typeof makePageState>
type EditorForm = ReturnType<typeof makeForm>
type RecordData = Record<string, unknown>
interface Column extends TableColumnDefinition { minWidth?: number; flag?: string }

const definitions = {
  group: { title: '来料检查配置', shortTitle: '配置', resource: 'content-groups', endpoint: '/qc/iqc/content-groups/', placeholder: '编码 / 检验类别 / 检查方法' },
  item: { title: '点检项目明细', shortTitle: '点检项目', resource: 'contents', endpoint: '/qc/iqc/contents/', placeholder: '编码 / 点检项目' },
} as const
const lookupDefs = {
  material: { label: '产品物料', endpoint: '/md/materials/', filter: { status: 'ENABLED' } },
  category: { label: '检验类别', endpoint: '/qc/config/categories/', filter: { is_active: 'true', scope: 'iqc' } },
  check_method: { label: '检查方法', endpoint: '/qc/config/check-methods/', filter: { is_active: 'true' } },
} as const
const valueTypes = [
  { value: 'NUMERIC', label: '数值' }, { value: 'TEXT', label: '选项文本' }, { value: 'SELECT', label: '选项' },
] as const
const limitKeys = ['upper_limit', 'lower_limit'] as const
const pageSizes = [20, 30, 50, 100]
const groupColumns: Column[] = [
  { key: 'code', label: '配置编码', minWidth: 126 }, { key: 'material_name', label: '产品物料', minWidth: 155 },
  { key: 'category_name', label: '检验类别', minWidth: 135 }, { key: 'check_method_name', label: '检查方法', minWidth: 135 },
  { key: 'remark', label: '备注', minWidth: 140 }, { key: 'is_required', label: '是否必检', width: 94, flag: '必检' },
  { key: 'is_active', label: '状态', width: 80 }, { key: 'created_at', label: '创建时间', minWidth: 158 },
]
const itemColumns: Column[] = [
  { key: 'code', label: '明细编码', minWidth: 120 }, { key: 'item_name', label: '点检项目', minWidth: 180 },
  { key: 'value_type_label', label: '判定方式', minWidth: 100 }, { key: 'tool', label: '检测工具', minWidth: 110 },
  { key: 'standard', label: '标准', minWidth: 145 }, { key: 'upper_limit', label: '上限', width: 80 },
  { key: 'lower_limit', label: '下限', width: 80 }, { key: 'unit', label: '单位', width: 75 },
  { key: 'is_key', label: '关键项', width: 85, flag: '关键项' }, { key: 'enabled_at', label: '启用时间', minWidth: 158 },
  { key: 'is_active', label: '状态', width: 80 }, { key: 'effective_inspection_requirement', label: '生效检验要求', minWidth: 145 },
]
const user = useUserStore()
const columnSettings = {
  group: useTableColumns({ accountKey: () => user.user?.id, pageKey: 'iqc-content-groups', columns: groupColumns }),
  item: useTableColumns({ accountKey: () => user.user?.id, pageKey: 'iqc-contents-detail', columns: itemColumns }),
}
function makePageState() {
  return { rows: [] as DataRow[], total: 0, page: 1, size: 30, keyword: '', applied: '', status: '', loading: false, error: '', version: 0 }
}
const groups = reactive(makePageState())
const items = reactive(makePageState())
const states: Record<Kind, PageState> = { group: groups, item: items }
const panels = computed(() => (['group', 'item'] as const).map((kind) => ({
  kind, ...definitions[kind], state: states[kind], settings: columnSettings[kind], columns: columnSettings[kind].visibleColumns.value,
})))
const materialRoots = [{ scope: 'all', name: '全部物料' }, { scope: 'common', name: '通用（未指定物料）' }] as const
const scope = ref<Scope>('common')
const materialSearch = ref('')
const materials = reactive({ rows: [] as DataRow[], total: 0, page: 0, loading: false, error: '', version: 0 })
const selectedMaterial = ref<DataRow>()
const selectedGroup = ref<DataRow>()
const sidebarMaterials = computed(() => selectedMaterial.value && !materials.rows.some((row) => row.id === selectedMaterial.value?.id)
  ? [selectedMaterial.value, ...materials.rows] : materials.rows)
const saving = ref(false)
const mutating = ref(false)
const busy = computed(() => saving.value || mutating.value)
const dateFormatter = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
let materialTimer: ReturnType<typeof setTimeout> | undefined
let mounted = true

function asRecord(value: unknown): RecordData | undefined {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? value as RecordData : undefined
}
function rowOf(value: unknown): DataRow | undefined {
  const row = asRecord(value)
  return typeof row?.id === 'number' ? row as DataRow : undefined
}
function str(value: unknown) { return typeof value === 'string' || typeof value === 'number' ? String(value) : '' }
function idOf(value: unknown) { return typeof value === 'number' ? value : null }
function messages(value: unknown): string[] {
  if (typeof value === 'string') return value.trim() ? [value] : []
  if (Array.isArray(value)) return value.flatMap(messages)
  return Object.values(asRecord(value) ?? {}).flatMap(messages)
}
class BusinessError extends Error {
  constructor(readonly data: RecordData) { super('请求失败') }
}
function unwrap(response: unknown): unknown {
  const body = asRecord(response)
  if (!body || typeof body.code !== 'number') return response
  if (body.code !== 0) throw new BusinessError(body)
  return body.data
}
function errorData(error: unknown): RecordData | undefined {
  return isAxiosError(error) ? asRecord(error.response?.data) : error instanceof BusinessError ? error.data : undefined
}
function messageFor(error: unknown, fallback: string): string {
  const body = errorData(error)
  return messages(body?.msg ?? body?.detail ?? body?.non_field_errors ?? body).join('；') || fallback
}
async function getPage(endpoint: string, params: RecordData, acceptsArray = false) {
  const result = unwrap(await request.get<unknown, unknown>(endpoint, { params }))
  const data = asRecord(result)
  const records = acceptsArray && Array.isArray(result) ? result : data?.records
  const total = acceptsArray && Array.isArray(result) ? result.length : data?.total
  if (!Array.isArray(records) || typeof total !== 'number') throw new Error('无效分页响应')
  return { rows: records.flatMap((value) => { const row = rowOf(value); return row ? [row] : [] }), total }
}
function nameWithCode(name: unknown, code: unknown, fallback: string) {
  return [str(name), str(code)].filter(Boolean).join(' / ') || fallback
}
function labelOf(row: DataRow, key: LookupKey) { return nameWithCode(row.name, row.code, `${lookupDefs[key].label} #${row.id}`) }
function groupLabel(row?: DataRow) {
  if (!row) return ''
  return [str(row.category_name), str(row.check_method_name)].filter(Boolean).join(' / ') || row.code || `配置 #${row.id}`
}
function canCreate(kind: Kind) {
  return kind === 'item' ? !!selectedGroup.value?.is_active
    : typeof scope.value !== 'number' || selectedMaterial.value?.status === 'ENABLED'
}
function createRestriction(kind: Kind) {
  return kind === 'group' ? '当前物料未启用，不可新增检查配置。' : '当前配置已停用，不可新增点检项目。'
}
function contextLabel(kind: Kind) {
  if (kind === 'item') {
    if (!selectedGroup.value) return '未选择检查配置'
    const suffix = selectedGroup.value.is_active ? '' : '（配置已停用，不可新增）'
    return groupLabel(selectedGroup.value) + suffix
  }
  if (scope.value === 'all') return '全部物料'
  if (scope.value === 'common') return '通用（未指定物料）'
  return selectedMaterial.value ? labelOf(selectedMaterial.value, 'material') + (canCreate('group') ? '' : '（未启用，不可新增）') : `物料 #${scope.value}`
}
function cellText(row: DataRow, key: string): string {
  const value = row[key]
  if (key === 'material_name') return nameWithCode(value, row.material_code, row.material === null ? '通用' : '—')
  if (key === 'value_type_label') return str(value) || valueTypes.find((option) => option.value === row.value_type)?.label || '—'
  if (key === 'is_key' || key === 'is_required') return value === true ? '是' : value === false ? '否' : '—'
  if (key === 'created_at' || key === 'enabled_at') {
    const date = new Date(str(value))
    return Number.isNaN(date.getTime()) ? '—' : dateFormatter.format(date)
  }
  return str(value) || '—'
}

async function loadMaterials(append = false) {
  const version = ++materials.version
  const page = append ? materials.page + 1 : 1
  materials.loading = true
  materials.error = ''
  if (!append) { materials.rows = []; materials.total = 0; materials.page = 0 }
  try {
    const result = await getPage(lookupDefs.material.endpoint, { search: materialSearch.value.trim() || undefined, page, pageSize: 30 })
    if (!mounted || version !== materials.version) return
    materials.rows = append ? [...new Map([...materials.rows, ...result.rows].map((row) => [row.id, row])).values()] : result.rows
    materials.total = result.total
    materials.page = page
  } catch (error) {
    if (mounted && version === materials.version) materials.error = messageFor(error, '物料加载失败。')
  } finally {
    if (mounted && version === materials.version) materials.loading = false
  }
}
watch(materialSearch, () => {
  clearTimeout(materialTimer)
  materials.version++
  materials.rows = []
  materials.total = 0
  materials.page = 0
  materials.error = ''
  materials.loading = true
  materialTimer = setTimeout(() => { void loadMaterials() }, 250)
})
function setScope(next: Scope) {
  if (scope.value === next) return
  selectedMaterial.value = typeof next === 'number' ? sidebarMaterials.value.find((row) => row.id === next) : undefined
  scope.value = next
  groups.page = 1
  chooseGroup(undefined)
  void load('group')
}
function groupRowClass({ row }: { row: DataRow }) { return row.id === selectedGroup.value?.id ? 'iqc-current-row' : '' }
function chooseGroup(row?: DataRow) {
  const previous = selectedGroup.value?.id
  selectedGroup.value = row
  if (previous === row?.id) return
  items.version++
  items.rows = []
  items.total = 0
  items.error = ''
  items.loading = false
  items.page = 1
  items.keyword = ''
  items.applied = ''
  items.status = ''
  if (row) void load('item')
}
async function load(kind: Kind) {
  const state = states[kind]
  const parent = selectedGroup.value?.id
  if (kind === 'item' && parent === undefined) return
  const version = ++state.version
  const material = scope.value === 'common' ? 'null' : scope.value === 'all' ? undefined : scope.value
  state.loading = true
  state.error = ''
  try {
    const result = await getPage(definitions[kind].endpoint, {
      page: state.page, pageSize: state.size, search: state.applied || undefined, is_active: state.status || undefined,
      ...(kind === 'group' ? { material } : { group: parent }),
    })
    if (!mounted || version !== state.version) return
    state.rows = result.rows
    state.total = result.total
    if (kind === 'group') chooseGroup(result.rows.find((row) => row.id === selectedGroup.value?.id) ?? result.rows[0])
  } catch (error) {
    if (!mounted || version !== state.version) return
    if (state.page > 1 && isAxiosError(error) && error.response?.status === 404) {
      state.page = 1
      void load(kind)
      return
    }
    state.rows = []
    state.total = 0
    state.error = messageFor(error, '加载失败。')
    if (kind === 'group') chooseGroup(undefined)
  } finally {
    if (mounted && version === state.version) state.loading = false
  }
}
function applySearch(kind: Kind) { const state = states[kind]; state.applied = state.keyword.trim(); state.page = 1; void load(kind) }
function resetSearch(kind: Kind) { states[kind].keyword = ''; states[kind].status = ''; applySearch(kind) }
function changePage(kind: Kind, page: number) {
  const state = states[kind]
  if (state.loading || state.page === page) return
  state.page = page
  void load(kind)
}
function changeSize(kind: Kind, size: number) {
  const state = states[kind]
  if (state.size === size) return
  state.size = size
  state.page = 1
  void load(kind)
}

function makeForm() {
  return { code: '', material: null as number | null, category: null as number | null, check_method: null as number | null,
    is_required: true, is_active: true, remark: '', item_name: '', value_type: 'NUMERIC', tool: '', standard: '',
    upper_limit: '', lower_limit: '', unit: '', is_key: false, inspection_requirement: '', enabled_at: null as Date | null }
}
function makeLookupState() { return { options: [] as Option[], loading: false, error: '', term: '', version: 0 } }
const editor = reactive({
  visible: false, kind: 'group' as Kind, id: null as number | null, parent: undefined as DataRow | undefined,
  form: makeForm(), baseline: makeForm(), error: '',
  codeStatus: 'idle' as 'idle' | 'loading' | 'failed' | 'ready', codeTouched: false,
})
const fieldErrors = reactive<Record<string, string>>({})
const lookups: Record<LookupKey, ReturnType<typeof makeLookupState>> = reactive({
  material: makeLookupState(), category: makeLookupState(), check_method: makeLookupState(),
})
const selections = reactive<Partial<Record<LookupKey, Option>>>({})
const editorLookups = computed<LookupKey[]>(() => editor.kind === 'group' ? ['material', 'category', 'check_method'] : [])
const editorTitle = computed(() => `${editor.id === null ? '新增' : '编辑'}${definitions[editor.kind].shortTitle}`)
const codeHint = computed(() => {
  if (editor.id !== null) return '可修改现有编码。'
  if (editor.codeStatus === 'failed') return '未取得建议编码，可手工填写或留空由系统生成。'
  if (editor.codeTouched) return '可手工填写，留空由系统生成。'
  if (editor.codeStatus === 'loading') return '正在获取建议编码，也可手工填写。'
  return '建议编码可修改，留空由系统生成。'
})
let editorVersion = 0
function ownsEditor(version: number) { return mounted && editor.visible && editorVersion === version }
function assignForm(row?: DataRow): EditorForm {
  const date = new Date(str(row?.enabled_at))
  return { ...makeForm(), code: str(row?.code), material: idOf(row?.material), category: idOf(row?.category),
    check_method: idOf(row?.check_method), remark: str(row?.remark),
    is_active: row?.is_active ?? true, is_required: row?.is_required !== false,
    item_name: str(row?.item_name), value_type: str(row?.value_type) || 'NUMERIC', tool: str(row?.tool),
    standard: str(row?.standard), upper_limit: str(row?.upper_limit), lower_limit: str(row?.lower_limit),
    unit: str(row?.unit), is_key: row?.is_key === true, inspection_requirement: str(row?.inspection_requirement),
    enabled_at: Number.isNaN(date.getTime()) ? null : date }
}
function openEditor(kind: Kind, row?: DataRow) {
  if (busy.value || (!row && !canCreate(kind)) || (kind === 'item' && !selectedGroup.value)) return
  const version = ++editorVersion
  editor.kind = kind
  editor.id = row?.id ?? null
  editor.parent = kind === 'item' ? selectedGroup.value : undefined
  editor.form = assignForm(row)
  editor.baseline = assignForm(row)
  editor.error = ''
  editor.codeStatus = 'idle'
  editor.codeTouched = false
  clearErrors()
  for (const key of Object.keys(lookups) as LookupKey[]) {
    Object.assign(lookups[key], makeLookupState(), { version: lookups[key].version + 1 })
    delete selections[key]
  }
  for (const key of editorLookups.value) {
    const id = editor.form[key]
    if (id !== null && row) selections[key] = { id, label: nameWithCode(row[`${key}_name`], row[`${key}_code`], `编号 ${id}`), retained: true }
  }
  if (!row && kind === 'group' && selectedMaterial.value?.status === 'ENABLED') {
    editor.form.material = selectedMaterial.value.id
    selections.material = { id: selectedMaterial.value.id, label: labelOf(selectedMaterial.value, 'material'), row: selectedMaterial.value }
  }
  editor.visible = true
  if (!row) void requestCode(kind, version)
}
async function requestCode(kind: Kind, version: number) {
  editor.codeStatus = 'loading'
  try {
    const code = await suggestInspectionCode({ section: 'iqc', resource: definitions[kind].resource })
    if (!ownsEditor(version)) return
    editor.codeStatus = 'ready'
    if (!editor.codeTouched && !saving.value && !fieldErrors.code && !editor.form.code.trim()) editor.form.code = code
  } catch {
    if (ownsEditor(version)) editor.codeStatus = 'failed'
  }
}
function setCode(value: string) { editor.codeTouched = true; editor.form.code = value; clearError('code') }
function lookupOptions(key: LookupKey) {
  const options = lookups[key].options
  const value = editor.form[key]
  const selection = selections[key]
  if (value === null || options.some((option) => option.id === value)) return options
  return [selection ?? { id: value, label: `编号 ${value}`, retained: true }, ...options]
}
function setLookup(key: LookupKey, value: unknown) {
  const id = idOf(value)
  if (editor.form[key] !== id) {
    const option = lookups[key].options.find((option) => option.id === id)
    if (option) selections[key] = option
    else delete selections[key]
  }
  editor.form[key] = id
  clearError(key)
}
async function searchLookup(key: LookupKey, term: string) {
  const version = editorVersion
  if (!ownsEditor(version)) return
  const state = lookups[key]
  const lookupVersion = ++state.version
  const def = lookupDefs[key]
  state.term = term.trim()
  state.loading = true
  state.error = ''
  state.options = []
  try {
    const result = await getPage(def.endpoint, { ...def.filter, page: 1, pageSize: 50, search: state.term || undefined }, true)
    if (!ownsEditor(version) || lookupVersion !== state.version) return
    state.options = result.rows.filter((row) => 'status' in def.filter ? row.status === 'ENABLED' : row.is_active === true)
      .map((row) => ({ id: row.id, label: labelOf(row, key), row }))
  } catch (error) {
    if (ownsEditor(version) && lookupVersion === state.version) state.error = messageFor(error, `加载${def.label}失败。`)
  } finally {
    if (ownsEditor(version) && lookupVersion === state.version) state.loading = false
  }
}
function clearError(key: string) { delete fieldErrors[key]; if (!Object.keys(fieldErrors).length) editor.error = '' }
function clearErrors() { Object.keys(fieldErrors).forEach((key) => delete fieldErrors[key]) }
function clearLimitsError() { limitKeys.forEach(clearError) }
function changeValueType() {
  clearError('value_type')
  clearLimitsError()
}
// Compare fixed-point decimal strings exactly; the DB's decimal range exceeds JS safe-integer precision.
function limitValue(raw: string): { text: string; scaled: bigint } | null | undefined {
  const text = raw.trim()
  if (!text) return null
  const parts = /^([+-]?)(?:(\d+)(?:\.(\d*))?|\.(\d+))$/.exec(text)
  if (!parts) return undefined
  const [, sign, whole = '0', decimals, fractionOnly] = parts
  const integral = whole.replace(/^0+(?=\d)/, '')
  const fraction = decimals ?? fractionOnly ?? ''
  if (integral.length > 12 || fraction.length > 6) return undefined
  const scaled = BigInt(integral + fraction.padEnd(6, '0')) * (sign === '-' ? -1n : 1n)
  const significantFraction = fraction.replace(/0+$/, '')
  return { text: `${scaled < 0n ? '-' : ''}${integral}${significantFraction ? `.${significantFraction}` : ''}`, scaled }
}
function validateLimits(form: EditorForm) {
  const limits = {} as Record<LimitKey, ReturnType<typeof limitValue>>
  for (const key of limitKeys) {
    limits[key] = limitValue(form[key])
    if (limits[key] === undefined) fieldErrors[key] = '请输入有效数字：整数最多 12 位，小数最多 6 位。'
  }
  if (limits.upper_limit && limits.lower_limit && limits.lower_limit.scaled > limits.upper_limit.scaled) {
    fieldErrors.lower_limit = '下限不能大于上限。'
  }
}
function validateEditor(): boolean {
  const form = editor.form
  if (editor.id !== null && editor.baseline.code && !form.code.trim()) fieldErrors.code = '已有编码不能清空。'
  for (const key of editorLookups.value) if (key !== 'material' && form[key] === null) fieldErrors[key] = `请选择${lookupDefs[key].label}。`
  if (editor.kind === 'item') {
    if (!form.item_name.trim()) fieldErrors.item_name = '请填写点检项目。'
    if (!valueTypes.some((option) => option.value === form.value_type)) fieldErrors.value_type = '请选择判定方式。'
    const rangeChanged = editor.id === null || form.value_type !== editor.baseline.value_type
      || limitKeys.some((key) => form[key].trim() !== editor.baseline[key].trim())
    if (form.value_type === 'NUMERIC' && rangeChanged) validateLimits(form)
    if (form.enabled_at && Number.isNaN(form.enabled_at.getTime())) fieldErrors.enabled_at = '请选择有效日期和时间。'
  }
  return !Object.keys(fieldErrors).length
}
function payloadFor(kind: Kind) {
  const keys: (keyof EditorForm)[] = kind === 'group'
    ? ['code', 'material', 'category', 'check_method', 'remark', 'is_required', 'is_active']
    : ['code', 'item_name', 'value_type', 'tool', 'standard', ...limitKeys, 'unit', 'is_key', 'inspection_requirement', 'enabled_at', 'is_active']
  const payload: RecordData = {}
  function normalize(form: EditorForm, key: keyof EditorForm) {
    if (key === 'upper_limit' || key === 'lower_limit') return limitValue(form[key])?.text ?? null
    const value = form[key]
    return value instanceof Date ? value.toISOString() : typeof value === 'string' ? value.trim() : value
  }
  // Clear inapplicable limits when switching types, but do not modify hidden legacy values on unrelated edits.
  const hideLimits = editor.form.value_type !== 'NUMERIC' && (editor.id === null || editor.form.value_type !== editor.baseline.value_type)
  for (const key of keys) {
    const next = (key === 'upper_limit' || key === 'lower_limit') && hideLimits ? null : normalize(editor.form, key)
    if (key === 'code' && !next) continue
    if (editor.id === null || next !== normalize(editor.baseline, key)) payload[key] = next
  }
  if (kind === 'item' && editor.id === null) payload.group = editor.parent?.id
  return payload
}
function showSaveError(error: unknown) {
  const data = errorData(error)
  const body = asRecord(data?.errors) ?? asRecord(data?.data) ?? data
  for (const key of [...Object.keys(editor.form), 'group']) {
    const issues = messages(body?.[key])
    if (issues.length) fieldErrors[key] = issues.join('；')
  }
  const summary = messages(body?.non_field_errors ?? data?.msg ?? data?.detail ?? body?.group)
  editor.error = summary.join('；') || (Object.keys(fieldErrors).length ? '请修正标注的字段后再保存。' : messageFor(error, '保存失败，请重试。'))
}
function rowUrl(kind: Kind, id: number) { return `${definitions[kind].endpoint}${id}/` }
async function save() {
  if (!editor.visible || busy.value) return
  const kind = editor.kind
  const id = editor.id
  const version = editorVersion
  editor.error = ''
  clearErrors()
  if (!validateEditor()) { editor.error = '请修正标注的字段后再保存。'; return }
  const payload = payloadFor(kind)
  if (id !== null && !Object.keys(payload).length) { editor.visible = false; return }
  saving.value = true
  try {
    unwrap(id === null ? await request.post<unknown, unknown>(definitions[kind].endpoint, payload)
      : await request.patch<unknown, unknown>(rowUrl(kind, id), payload))
    if (!ownsEditor(version)) return
    editor.visible = false
    ElMessage.success('已保存')
    if (id === null) states[kind].page = 1
    await load(kind)
  } catch (error) {
    if (ownsEditor(version)) showSaveError(error)
  } finally { saving.value = false }
}
async function mutate(kind: Kind, row: DataRow, mode: 'delete' | 'status') {
  if (busy.value) return
  const action = mode === 'delete' ? '删除' : row.is_active ? '停用' : '启用'
  const label = kind === 'group' ? groupLabel(row) : cellText(row, 'item_name')
  mutating.value = true
  try {
    const consequence = mode === 'delete' ? (kind === 'group' ? '有点检明细的配置不能删除。' : '删除后无法恢复。')
      : row.is_active && kind === 'group' ? '停用后不可新增点检项目，已有明细仍可查看。' : ''
    const confirmed = await ElMessageBox.confirm(`确认${action}「${label}」？${consequence}`, `${action}确认`,
      { type: mode === 'delete' || row.is_active ? 'warning' : 'info', confirmButtonText: action, cancelButtonText: '取消' }).then(() => true, () => false)
    if (!confirmed || !mounted) return
    unwrap(mode === 'delete' ? await request.delete<unknown, unknown>(rowUrl(kind, row.id))
      : await request.patch<unknown, unknown>(rowUrl(kind, row.id), { is_active: !row.is_active }))
    if (!mounted) return
    ElMessage.success(`已${action}`)
    const state = states[kind]
    if ((mode === 'delete' || state.status) && state.page > 1 && state.rows.length === 1 && state.rows[0].id === row.id) state.page--
    await load(kind)
  } catch (error) {
    if (mounted) ElMessage.error(messageFor(error, `${action}失败，请重试。`))
  } finally { mutating.value = false }
}
onMounted(() => { void loadMaterials(); void load('group') })
onBeforeUnmount(() => { mounted = false; clearTimeout(materialTimer) })
</script>

<style scoped>
/* Hallmark · shape: app screen · genre: modern-minimal · theme: QMS MES reference · signature: scope and linked inspection tables · v2.0.0 */
/* Hallmark · pre-emit critique: P3 H4 E4 S5 R5 V3 · weakest: V, keep the reference geometry and clarify the selected configuration in the detail heading. */
.iqc-page { --space-1: 4px; --space-2: 8px; --space-3: 12px; --space-4: 16px; display: grid;
  grid-template-columns: minmax(180px, 238px) minmax(0, 1fr); min-width: 0; }
.material-pane { display: flex; flex-direction: column; gap: var(--space-2); min-height: 0; min-width: 0;
  padding: var(--space-3); border-right: 1px solid var(--el-border-color-light); background: var(--el-fill-color-lighter); }
h2 { margin: 0; min-width: 0; overflow-wrap: break-word; text-wrap: balance; font-size: var(--el-font-size-base); }
.material-pane h2 { padding-bottom: var(--space-1); }
.material-root { display: grid; gap: var(--space-1); padding-bottom: var(--space-2); border-bottom: 1px solid var(--el-border-color-light); }
.material-list { display: grid; align-content: start; gap: var(--space-1); overflow: auto; min-height: 0; }
.material-option { display: flex; align-items: center; justify-content: space-between; gap: var(--space-1);
  min-width: 0; width: 100%; min-height: 36px; padding: var(--space-1) var(--space-2); border: 1px solid transparent;
  border-radius: var(--el-border-radius-base); background: transparent; color: var(--el-text-color-primary);
  font: inherit; text-align: left; white-space: nowrap; cursor: pointer; }
.material-option:hover { background: var(--el-fill-color-light); }
.material-option:active { background: var(--el-color-primary-light-8); }
.material-option[aria-pressed='true'] { border-color: var(--el-color-primary-light-7); background: var(--el-color-primary-light-9); font-weight: 600; }
.material-label, .panel-context { min-width: 0; white-space: nowrap; text-overflow: ellipsis; overflow: clip; }
.material-option small { flex: none; color: var(--el-text-color-secondary); }
.more-materials { justify-self: start; margin: var(--space-2); }
.iqc-tables { display: grid; min-width: 0; min-height: 0; grid-template-rows: minmax(219px, 1fr) minmax(219px, 1fr); overflow: auto; }
.iqc-panel { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
.iqc-panel + .iqc-panel { border-top: 1px solid var(--el-border-color); }
.panel-title { display: flex; gap: var(--space-3); align-items: baseline; padding: var(--space-2) var(--space-3) 0; }
.panel-context { color: var(--el-text-color-secondary); font-size: var(--el-font-size-small); }
.panel-toolbar { padding: var(--space-2) var(--space-3); min-height: 48px; height: auto; flex-wrap: wrap; }
.toolbar-filters, .toolbar-actions { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; }
.toolbar-filters :deep(.el-button + .el-button), .toolbar-actions :deep(.el-button + .el-button) { margin-left: 0; }
.keyword-control { width: 206px; }
.status-control { width: 106px; }
.table-body { flex: 1; min-height: 68px; min-width: 0; }
.table-body :deep(.iqc-current-row) { --el-table-tr-bg-color: var(--el-color-primary-light-9); --el-table-row-hover-bg-color: var(--el-color-primary-light-9); }
.table-body :deep(.el-table__row.iqc-current-row > td.el-table__cell) { background-color: var(--el-color-primary-light-9); }
.table-body .el-button + .el-button { margin-left: var(--space-2); }
.panel-pager { flex: 0 0 42px; height: 42px; padding: 0 var(--space-3); overflow: auto; }
.panel-feedback { padding: var(--space-2); color: var(--el-text-color-secondary); line-height: 1.5; white-space: normal; }
.iqc-editor { max-height: 63dvh; overflow-y: auto; padding: var(--space-1); }
.editor-alert { margin-bottom: var(--space-3); }
.lookup-select { width: 100%; }
.field-help { line-height: 1.45; margin-top: var(--space-1); flex-basis: 100%; color: var(--el-text-color-secondary); font-size: var(--el-font-size-small); }
.iqc-page :focus-visible, .iqc-editor :focus-visible { outline: 2px solid var(--el-color-primary-dark-2); outline-offset: -2px; }
.iqc-page :deep(button:disabled), .iqc-editor :deep(button:disabled) { cursor: not-allowed; opacity: 0.55; }
@media (max-width: 780px) {
  .iqc-page { grid-template-columns: minmax(0, 1fr); grid-template-rows: auto minmax(0, 1fr); }
  .material-pane { border-right: 0; border-bottom: 1px solid var(--el-border-color-light); }
  .material-root { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .material-list { max-height: 90px; }
  .panel-pager { justify-content: flex-start; }
}
</style>
