<template>
  <div class="qms-page interfaces">
    <header class="page-head"><h1>接口配置</h1></header>
    <el-tabs v-model="tab" aria-label="接口配置分类">
      <el-tab-pane label="标准入站" name="inbound" />
      <el-tab-pane label="出站配置" name="outbound" />
    </el-tabs>
    <div v-if="tab === 'inbound'" class="qms-toolbar toolbar">
      <el-input v-model="query" clearable placeholder="搜索中文业务、来源或接口路径" aria-label="搜索标准入站接口" />
      <span class="toolbar-spacer"/>
      <TableColumnSettings :settings="inboundColumns"/>
      <template v-if="selectedEntry">
        <el-switch :model-value="catalog.switchState(selectedEntry) === true" :disabled="!catalog.canToggle(selectedEntry) || toggleBusy || catalog.loading.value"
          :aria-label="`启用${selectedEntry.name}`" @change="setInboundSwitch(selectedEntry, $event === true)"/>
        <span class="selected-hint">启用「{{ selectedEntry.name }}」</span>
      </template>
      <span v-else class="selected-hint muted">选中一行后可启用</span>
      <el-button :disabled="!catalog.authConfig.value || catalog.loading.value" @click="openAuth">鉴权配置</el-button>
      <el-button type="primary" @click="goDebug">接口调试</el-button>
    </div>
    <div v-if="tab === 'outbound'" class="qms-toolbar toolbar">
      <el-tag type="info" effect="plain">仅保存配置，未接入发送</el-tag>
      <span class="toolbar-spacer"/>
      <TableColumnSettings :settings="outboundColumns"/>
      <el-button type="primary" :disabled="!options" @click="openConfig()">新增出站配置</el-button>
    </div>
    <el-alert v-if="error" type="error" :title="error" :closable="false" role="alert" />
    <div class="qms-page__body">
      <el-table v-if="tab === 'inbound'" v-loading="catalog.loading.value" :data="visibleCatalog" border stripe height="100%" class="qms-table"
        row-key="name" :row-class-name="catalogRowClass" @row-click="selectEntry">
        <el-table-column v-for="column in inboundVisible" :key="column.key" :prop="column.key" :label="column.label" :min-width="column.minWidth" show-overflow-tooltip>
          <template #default="{ row }">
            <code v-if="column.key === 'path'">{{ catalog.entryPath(row) || '—' }}</code>
            <el-tag v-else-if="column.key === 'status'" :type="catalog.isEffective(row) ? 'success' : 'info'" effect="plain">{{ catalog.catalogStatus(row) }}</el-tag>
            <template v-else>{{ row[column.key] ?? '—' }}</template>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="150"><template #default="{ row }">
          <el-button v-if="row.master" type="primary" link @click.stop="openFieldConfig(row)">接口配置</el-button>
          <el-button v-else-if="row.key" type="primary" link @click.stop="goDebugWith(row)">接口调试</el-button>
          <el-button v-if="catalog.masterFailed.value && (row.key || row.master)" link @click="catalog.load">重试</el-button>
        </template></el-table-column>
      </el-table>
      <el-table v-else v-loading="loading" :data="configs" border stripe height="100%" class="qms-table">
        <el-table-column v-for="column in outboundVisible" :key="column.key" :prop="column.key" :label="column.label" :min-width="column.minWidth" show-overflow-tooltip>
          <template #default="{ row }">
            <template v-if="column.key === 'event'">{{ eventLabel(row.event_type) }} / 完结时（仅配置）</template>
            <template v-else-if="column.key === 'mapping'">{{ Object.keys(row.field_mapping).length }} 项</template>
            <el-tag v-else-if="column.key === 'is_active'" :type="row.is_active ? 'success' : 'info'">{{ row.is_active ? '启用' : '停用' }}</el-tag>
            <template v-else>{{ row[column.key] ?? '—' }}</template>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="90"><template #default="{ row }"><el-button link type="primary" :disabled="!options" @click="openConfig(row)">编辑</el-button></template></el-table-column>
      </el-table>
    </div>
    <div v-if="tab === 'outbound'" class="qms-toolbar pagination" aria-label="出站配置分页">
      <el-pagination :current-page="page" :page-size="30" :total="total" layout="total, prev, pager, next" @current-change="changePage"/>
    </div>

    <el-dialog v-model="fieldOpen" :title="`接口配置 · ${fieldTitle}`" width="min(680px, 96vw)" :close-on-click-modal="false" :close-on-press-escape="!fieldSaving" :show-close="!fieldSaving">
      <el-alert type="info" :closable="false" class="field-config__hint"
        title="关闭的参数不再属于接口契约，报文带上会按未定义字段返回 400；改过的参数名同步到接口调试页，旧名不再接受。" />
      <el-table :data="fieldRows" border size="small" max-height="420" class="qms-table">
        <el-table-column label="参数" min-width="180">
          <template #default="{ row }">
            <span>{{ row.label }}</span>
            <el-tag v-if="row.required" size="small" type="danger" effect="plain" class="field-config__tag">必填</el-tag>
            <div class="field-config__field">{{ row.field }}</div>
          </template>
        </el-table-column>
        <el-table-column label="对外参数名" min-width="200">
          <template #default="{ row }">
            <el-input v-model="row.external_name" size="small" maxlength="64" :disabled="!row.enabled || fieldSaving"
              :placeholder="row.field" :aria-label="`${row.label} 的对外参数名`" />
          </template>
        </el-table-column>
        <el-table-column label="是否启用" width="110" align="center">
          <template #default="{ row }">
            <el-switch :model-value="row.enabled" :disabled="row.required || fieldSaving"
              :aria-label="`启用${row.label}`" @change="row.enabled = $event === true" />
          </template>
        </el-table-column>
      </el-table>
      <el-alert v-if="fieldError" type="error" :title="fieldError" :closable="false" role="alert" class="field-config__error" />
      <template #footer>
        <div class="field-config__footer">
          <el-button link :disabled="fieldSaving" @click="resetFieldConfigRows">恢复默认</el-button>
          <span class="field-config__spacer" />
          <el-button :disabled="fieldSaving" @click="fieldOpen = false">取消</el-button>
          <el-button type="primary" :loading="fieldSaving" @click="submitFieldConfig">保存</el-button>
        </div>
      </template>
    </el-dialog>

    <el-dialog v-model="authOpen" title="标准入站统一鉴权配置" width="min(530px, 95vw)" :close-on-click-modal="false" :close-on-press-escape="!authSaving" :show-close="!authSaving" @closed="authForm.password = ''">
      <el-form label-position="top" :disabled="authSaving" @submit.prevent="submitAuth">
        <el-form-item label="统一接口账号" :required="authForm.enabled"><el-input v-model="authForm.account" aria-label="统一接口账号" autocomplete="off" maxlength="150" /></el-form-item>
        <el-form-item label="统一接口密码" :required="authForm.enabled && (!catalog.authConfig.value?.has_password || authForm.account.trim() !== catalog.authConfig.value?.account)"><el-input v-model="authForm.password" :type="showAuthPassword ? 'text' : 'password'" aria-label="统一接口密码" autocomplete="new-password" maxlength="256" :placeholder="catalog.authConfig.value?.has_password ? '已设置，留空保留现有密码' : ''"><template #append><el-button :aria-pressed="showAuthPassword" @click="showAuthPassword = !showAuthPassword">{{ showAuthPassword ? '隐藏' : '查看' }}</el-button></template></el-input></el-form-item>
        <el-form-item label="启用统一鉴权"><el-switch v-model="authForm.enabled" aria-label="启用统一鉴权" /></el-form-item>
        <el-alert v-if="authError" type="error" :title="authError" :closable="false" role="alert" />
      </el-form>
      <template #footer><el-button :disabled="authSaving" @click="authOpen = false">取消</el-button><el-button type="primary" :loading="authSaving" @click="submitAuth">保存</el-button></template>
    </el-dialog>
    <el-dialog v-model="savedPasswordOpen" title="接口密码已保存" width="min(530px, 95vw)" :close-on-click-modal="false" @closed="savedPassword = ''">
      <el-form label-position="top">
        <el-form-item label="本次设置的密码"><el-input :model-value="savedPassword" :type="showSavedPassword ? 'text' : 'password'" readonly aria-label="本次设置的密码" autocomplete="off"><template #append><el-button :aria-pressed="showSavedPassword" @click="showSavedPassword = !showSavedPassword">{{ showSavedPassword ? '隐藏' : '查看' }}</el-button></template></el-input></el-form-item>
      </el-form>
      <p>关闭后无法再次查看此密码。</p>
      <template #footer><el-button type="primary" @click="savedPasswordOpen = false">完成</el-button></template>
    </el-dialog>
    <el-dialog v-model="editing" :title="editId === undefined ? '新增出站配置' : '编辑出站配置'" width="min(720px, 95vw)" :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving">
      <el-form label-position="top" :disabled="saving" @submit.prevent="submit">
        <div class="form-grid">
          <el-form-item label="目标系统编码" required><el-input v-model="form.target_system" aria-label="目标系统编码" maxlength="64"/></el-form-item>
          <el-form-item label="业务功能" required><el-select v-model="form.event_type" aria-label="业务功能"><el-option v-for="o in options?.event_types" :key="o.value" v-bind="o"/></el-select></el-form-item>
        </div>
        <el-form-item label="目标地址（仅记录，不发送）" required><el-input v-model="form.target_url" aria-label="目标地址" placeholder="https://example.invalid/api/results"/></el-form-item>
        <el-form-item label="触发事件（仅配置）"><el-input model-value="检验完结" readonly aria-label="触发事件"/></el-form-item>
        <el-form-item label="字段映射" required>
          <div class="mappings"><div v-for="(entry, i) in mappings" :key="entry.key" class="mapping-row">
            <el-select v-model="entry.source" :aria-label="`来源字段 ${i + 1}`" placeholder="QMS 来源字段"><el-option v-for="o in options?.source_fields" :key="o.value" v-bind="o"/></el-select>
            <el-input v-model="entry.target" :aria-label="`目标字段 ${i + 1}`" placeholder="外部目标字段" maxlength="64"/>
            <el-button link type="danger" :disabled="mappings.length === 1" @click="mappings.splice(i, 1)">删除</el-button>
          </div><el-button :disabled="mappings.length >= 30" @click="addMapping()">新增映射</el-button></div>
        </el-form-item>
        <el-checkbox v-model="form.is_active">启用配置</el-checkbox>
        <el-alert v-if="formError" type="error" :title="formError" :closable="false" role="alert"/>
      </el-form>
      <template #footer><el-button :disabled="saving" @click="editing = false">取消</el-button><el-button type="primary" :loading="saving" @click="submit">保存</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import TableColumnSettings from '@/components/TableColumnSettings.vue'
import { useTableColumns } from '@/composables/useTableColumns'
import { useUserStore } from '@/stores/user'
import { isAxiosError } from 'axios'
import { fetchFieldConfig, fetchIntegrationOptions, listDispatch, resetFieldConfig, saveDispatch, saveFieldConfig,
  saveInboundAuth, saveReceiverSwitch, saveMasterSwitch } from '@/api/integrationPlatform'
import type { DispatchConfig, FieldOption, IntegrationOptions, MasterKey } from '@/api/integrationPlatform'
import { useInboundCatalog, type CatalogEntry } from './integrationContracts'

const router = useRouter()
const tab = ref('inbound'), query = ref('')
const catalog = useInboundCatalog()
const user = useUserStore()
const selectedEntry = ref<CatalogEntry>()
function selectEntry(row: CatalogEntry) { if (catalog.switchState(row) !== undefined) selectedEntry.value = row }
function catalogRowClass({ row }: { row: CatalogEntry }) { return selectedEntry.value?.name === row.name ? 'is-selected' : '' }
const inboundColumns = useTableColumns({
  accountKey: () => user.user?.id, pageKey: 'sys-integration-inbound',
  columns: [
    { key: 'group', label: '业务分类', minWidth: 115 }, { key: 'name', label: '接收内容', minWidth: 160 },
    { key: 'destination', label: '对应功能', minWidth: 155 }, { key: 'path', label: '标准入口', minWidth: 300 },
    { key: 'status', label: '接入状态', minWidth: 195 },
  ],
})
const outboundColumns = useTableColumns({
  accountKey: () => user.user?.id, pageKey: 'sys-integration-outbound',
  columns: [
    { key: 'target_system', label: '目标系统', minWidth: 130 }, { key: 'event', label: '业务功能 / 触发方式', minWidth: 195 },
    { key: 'target_url', label: '目标地址（仅记录）', minWidth: 230 }, { key: 'mapping', label: '映射字段', minWidth: 110 },
    { key: 'is_active', label: '启用状态', minWidth: 105 },
  ],
})
const inboundVisible = inboundColumns.visibleColumns
const outboundVisible = outboundColumns.visibleColumns

const authOpen = ref(false), authSaving = ref(false), authError = ref('')
const savedPasswordOpen = ref(false), savedPassword = ref(''), showAuthPassword = ref(false), showSavedPassword = ref(false)
const authForm = ref({ enabled: false, account: '', password: '' })
const toggleBusy = ref(false)

watch(tab, value => { if (value === 'inbound') void catalog.load() }, { immediate: true })

// ————— 接口配置：参数字典 —————
const fieldOpen = ref(false), fieldSaving = ref(false), fieldError = ref('')
const fieldKey = ref<MasterKey>('product')
const fieldTitle = ref('')
const fieldRows = ref<FieldOption[]>([])

async function openFieldConfig(row: CatalogEntry) {
  if (!row.master) return
  fieldKey.value = row.master
  fieldTitle.value = row.name
  fieldRows.value = []
  fieldError.value = ''
  fieldOpen.value = true
  await loadFieldConfig()
}

async function loadFieldConfig() {
  try {
    const response = await fetchFieldConfig(fieldKey.value)
    fieldRows.value = response.data.interfaces[0]?.fields || []
  } catch (error) { fieldError.value = errorText(error, '参数配置读取失败，请稍后重试。') }
}

function resetFieldConfigRows() {
  fieldRows.value = fieldRows.value.map(row => ({
    ...row, enabled: true, external_name: row.field,
  }))
}

async function submitFieldConfig() {
  fieldSaving.value = true
  fieldError.value = ''
  try {
    const response = await saveFieldConfig(fieldKey.value, fieldRows.value.map(row => ({
      field: row.field, enabled: row.enabled, external_name: (row.external_name || '').trim(),
    })))
    fieldRows.value = response.data.fields
    ElMessage.success('接口配置已保存，接口调试页已同步')
    catalog.masterFailed.value = false
    await catalog.load()
  } catch (error) { fieldError.value = errorText(error, '保存失败，请核对参数名是否重复或非法。') }
  finally { fieldSaving.value = false }
}

function goDebug() { void router.push({ name: 'integration-debug' }) }
function goDebugWith(row: CatalogEntry) {
  const key = row.key === 'auth' ? 'unified-auth' : row.key === 'arrival' ? 'purchase-arrivals' : row.master ? `masterdata-${row.master}` : ''
  void router.push({ name: 'integration-debug', query: key ? { api: key } : {} })
}

async function setInboundSwitch(row: CatalogEntry, enabled: boolean) {
  if (toggleBusy.value || !catalog.canToggle(row) || catalog.switchState(row) === enabled) return
  const auth = catalog.authConfig.value
  if (row.key === 'auth' && enabled && (!auth?.account || !auth.has_password)) { openAuth(); return }
  toggleBusy.value = true
  try {
    if (row.key === 'auth' && auth) {
      if (!enabled) {
        try { await ElMessageBox.confirm('关闭统一鉴权会使所有已签发的入站令牌失效。', '停用统一鉴权', { type: 'warning' }) }
        catch { return }
      }
      catalog.authConfig.value = await saveInboundAuth({ account: auth.account, enabled })
    } else if (row.key === 'arrival') catalog.receiverConfig.value = await saveReceiverSwitch({ enabled })
    else if (row.master && catalog.masters.value) catalog.masters.value[row.master] = (await saveMasterSwitch(row.master, { enabled })).data
  } catch (e) { ElMessage.error(errorText(e, '启用状态保存失败。')); void catalog.load() }
  finally { toggleBusy.value = false }
}

function openAuth() {
  const current = catalog.authConfig.value
  if (!current) return
  authForm.value = { enabled: current.enabled, account: current.account, password: '' }
  authError.value = ''
  showAuthPassword.value = false
  authOpen.value = true
}
async function submitAuth() {
  const current = catalog.authConfig.value
  if (authSaving.value || !current) return
  const { enabled, password } = authForm.value
  const account = authForm.value.account.trim()
  authError.value = ''
  if (enabled && !account) { authError.value = '启用鉴权前请填写统一接口账号。'; return }
  if (account && (!current.has_password || account !== current.account) && !password) { authError.value = '请为该接口账号设置密码。'; return }
  if (password && password.length < 8) { authError.value = '接口密码至少需要 8 位。'; return }
  authSaving.value = true
  try {
    catalog.authConfig.value = await saveInboundAuth({ enabled, account, ...(password ? { password } : {}) })
    authOpen.value = false
    if (password) { showSavedPassword.value = false; savedPassword.value = password; savedPasswordOpen.value = true }
  } catch (e) { authError.value = errorText(e, '鉴权配置保存失败。') }
  finally { authForm.value.password = ''; authSaving.value = false }
}

const visibleCatalog = computed(() => {
  const q = query.value.trim().toLowerCase()
  return catalog.groups.filter(g => `${g.group} ${g.name} ${g.destination} ${catalog.entryPath(g)} ${catalog.catalogStatus(g)} mes erp`.toLowerCase().includes(q))
})

const configs = ref<DispatchConfig[]>([])
const options = ref<IntegrationOptions>(), loading = ref(false), error = ref(''), page = ref(1), total = ref(0)
let loadId = 0
const eventLabel = (name: string) => ['IQC_COMPLETED'].includes(name) ? '来料检验完成' : /purchase.?arrival/i.test(name) ? '采购到货接收' : name
function errorText(e: unknown, fallback: string) {
  if (!isAxiosError(e)) return fallback
  const data: unknown = e.response?.data
  if (typeof data !== 'object' || !data) return fallback
  const { fields, detail, msg, ...errors } = data as Record<string, unknown>
  if (fields && typeof fields === 'object') {
    for (const value of Object.values(fields)) {
      if (typeof value === 'string' && value) return value
      if (Array.isArray(value) && typeof value[0] === 'string') return value[0]
    }
  }
  if (typeof detail === 'string' && detail) return detail
  if (typeof msg === 'string' && msg) return msg
  delete errors.code
  for (const value of Object.values(errors)) {
    if (typeof value === 'string' && value) return value
    if (Array.isArray(value) && typeof value[0] === 'string') return value[0]
  }
  return fallback
}
async function load() {
  const id = ++loadId
  error.value = ''; loading.value = false
  if (tab.value !== 'outbound') return
  loading.value = true
  try {
    const [listing, meta] = await Promise.all([listDispatch({ page: page.value, pageSize: 30 }), fetchIntegrationOptions()])
    if (id === loadId) { configs.value = listing.data.records; total.value = listing.data.total; options.value = meta.data }
  } catch (e) { if (id === loadId) error.value = errorText(e, '出站配置加载失败') }
  finally { if (id === loadId) loading.value = false }
}
watch(tab, () => { page.value = 1; total.value = 0; void load() })
function changePage(value: number) { page.value = value; void load() }

const editing = ref(false), saving = ref(false), editId = ref<number>(), formError = ref('')
const blank = () => ({ target_system: '', target_url: '', event_type: 'IQC_COMPLETED', field_mapping: {}, is_active: false })
const form = ref<Omit<DispatchConfig, 'id'>>(blank()), mappings = ref<{ key: number; target: string; source: string }[]>([])
let nextKey = 0
function addMapping(target = '', source = '') { mappings.value.push({ key: ++nextKey, target, source }) }
function openConfig(row?: DispatchConfig) {
  editId.value = row?.id; form.value = row ? { ...row } : blank(); formError.value = ''; mappings.value = []
  for (const [target, source] of Object.entries(form.value.field_mapping)) addMapping(target, source)
  if (!mappings.value.length) addMapping()
  editing.value = true
}
async function submit() {
  if (saving.value) return
  formError.value = ''
  const pairs = mappings.value.map(x => [x.target.trim(), x.source] as const)
  if (!form.value.target_system.trim() || !form.value.target_url.trim() || pairs.some(([a, b]) => !a || !b)) { formError.value = '请填写目标系统、地址和每组字段映射。'; return }
  if (new Set(pairs.map(x => x[0])).size !== pairs.length) { formError.value = '同一目标字段不能重复配置。'; return }
  saving.value = true
  try {
    const { target_system, target_url, event_type, is_active } = form.value
    await saveDispatch(editId.value, { target_system: target_system.trim(), target_url: target_url.trim(), event_type, is_active, field_mapping: Object.fromEntries(pairs) })
    editing.value = false; void load()
  } catch (e) { formError.value = errorText(e, '保存失败，请核对配置。') }
  finally { saving.value = false }
}
</script>

<style scoped>
/* Hallmark · shape: app screen · genre: QMS system settings · theme: inherited tokens */
.interfaces { min-width: 0; }
.page-head { padding: 12px 16px 0; }
h1 { margin: 0; min-width: 0; overflow-wrap: break-word; font-size: var(--el-font-size-large); }
.interfaces > .el-tabs { padding-inline: 16px; }
.interfaces :deep(.el-tabs__header) { margin-bottom: 0; }
.toolbar { gap: 8px; padding: 8px 16px; min-height: 48px; height: auto; flex-wrap: wrap; }
.toolbar .el-input { width: 260px; }
.toolbar .el-select { width: 150px; }
.toolbar-spacer { margin-inline-start: auto; }
.selected-hint { font-size: 12px; color: var(--el-text-color-regular); }
.interfaces :deep(.is-selected > td.el-table__cell) { background: var(--el-color-primary-light-9); }
.pagination { justify-content: flex-end; padding: 8px 16px; }
.muted { color: var(--el-text-color-secondary); }
.form-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 225px), 1fr)); gap: 0 12px; }
.mapping-row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)) auto; gap: 8px; margin-bottom: 8px; }
.mappings { width: 100%; }
.interfaces :deep(button:focus-visible) { outline: 2px solid var(--el-color-primary); outline-offset: 1px; }
.field-config__hint { margin-bottom: 10px; }
.field-config__tag { margin-left: 6px; }
.field-config__field { font-size: 12px; color: var(--el-text-color-secondary); font-family: var(--qms-mono, monospace); }
.field-config__error { margin-top: 10px; }
.field-config__footer { display: flex; align-items: center; }
.field-config__spacer { flex: 1; }
</style>