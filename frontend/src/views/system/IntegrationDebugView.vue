<template>
  <div class="qms-page api-debug">
    <header class="page-head"><h1>接口调试</h1></header>
    <div class="debug-layout">
      <aside class="api-nav" aria-label="接口列表">
        <div class="api-nav__search">
          <el-input v-model="filter" clearable placeholder="搜索接口名称或路径" aria-label="搜索接口" size="small"/>
        </div>
        <el-scrollbar height="100%">
          <div v-for="section in sections" :key="section.label" class="api-nav__section">
            <button type="button" class="api-nav__group" :aria-expanded="!collapsed[section.label]" @click="toggleSection(section.label)">
              <span>{{ section.label }}</span><span class="api-nav__count">{{ section.apis.length }}</span>
            </button>
            <template v-if="!collapsed[section.label]">
              <button v-for="api in section.apis" :key="api.key" type="button" class="api-nav__item"
                :class="{ 'is-active': api.key === selectedKey }" @click="select(api.key)">
                <span class="api-nav__name">{{ api.name }}</span>
                <el-tag size="small" :type="api.enabled ? 'success' : 'info'" effect="plain">{{ api.enabled ? '已启用' : '未启用' }}</el-tag>
              </button>
            </template>
          </div>
          <p v-if="!sections.length" class="api-nav__empty">没有匹配的接口</p>
        </el-scrollbar>
      </aside>

      <section class="api-panel" aria-label="接口详情">
        <template v-if="current">
          <div class="api-panel__head">
            <div>
              <h2>{{ current.name }}</h2>
              <p class="api-panel__path"><el-tag size="small" type="warning" effect="dark">{{ current.method }}</el-tag> <code>{{ current.path }}</code></p>
            </div>
            <el-tag :type="current.enabled ? 'success' : 'info'">{{ current.enabled ? '接口已启用' : '接口未启用，不能发送' }}</el-tag>
          </div>
          <el-alert v-if="current.description" :title="current.description" type="info" :closable="false" class="api-panel__desc"/>
          <p class="api-panel__hint">正式对接使用 HTTPS；除统一鉴权换取令牌外，其余接口都要带 <code>Authorization: Bearer &lt;access_token&gt;</code>。调试请求会真实写入当前环境，发送前会再次确认。</p>

          <div class="api-panel__columns">
            <div>
              <h3>请求字段</h3>
              <el-table :data="current.fieldRows" border size="small" max-height="300" empty-text="该接口没有请求字段">
                <el-table-column prop="name" label="字段" min-width="170"/>
                <el-table-column prop="type" label="类型" width="90"/>
                <el-table-column label="必填" width="70"><template #default="{ row }">{{ row.required ? '是' : '否' }}</template></el-table-column>
                <el-table-column prop="summary" label="含义与约束" min-width="230"/>
              </el-table>
            </div>
          </div>

          <div class="api-panel__request">
            <div class="api-panel__request-head">
              <h3>请求参数</h3>
              <el-button link type="primary" @click="fillExample">填入示例</el-button>
            </div>
            <el-alert v-if="!current.enabled" title="该接口当前未启用，启用后才能在接口配置页打开接收开关。" type="info" :closable="false"/>
            <el-form v-else label-position="top" :disabled="sending" @submit.prevent="send">
              <el-form-item v-if="!isAuth" label="Bearer 令牌" required>
                <el-input v-model="token" type="password" autocomplete="off" aria-label="Bearer 令牌" placeholder="在统一鉴权接口换取或在下方用接口账号取令牌"/>
              </el-form-item>
              <el-form-item v-if="!isAuth" label="或者用接口账号取令牌" :class="'field-note'">
                <div class="token-row">
                  <el-input v-model="account" autocomplete="off" aria-label="调试接口账号" placeholder="统一接口账号"/>
                  <el-input v-model="password" type="password" autocomplete="off" aria-label="调试接口密码" placeholder="统一接口密码"/>
                  <el-button :loading="issuing" @click="issueToken">取令牌</el-button>
                </div>
              </el-form-item>
              <template v-if="isAuth">
                <el-form-item label="接口账号" required><el-input v-model="account" autocomplete="off" aria-label="调试接口账号"/></el-form-item>
                <el-form-item label="接口密码" required><el-input v-model="password" type="password" autocomplete="off" aria-label="调试接口密码"/></el-form-item>
              </template>
              <el-form-item v-else label="JSON 请求体" required>
                <el-input v-model="body" type="textarea" :rows="10" aria-label="JSON 请求体" spellcheck="false"/>
              </el-form-item>
              <el-button type="primary" native-type="submit" :loading="sending">发送请求</el-button>
            </el-form>
            <el-alert v-if="error" type="error" :title="error" :closable="false" class="api-panel__error"/>
          </div>

          <template v-if="status">
            <h3>返回响应 <el-tag :type="status < 400 ? 'success' : 'danger'" size="small">HTTP {{ status }}</el-tag></h3>
            <pre class="api-panel__response">{{ result }}</pre>
          </template>

          <h3>返回示例</h3>
          <template v-for="item in current.examples" :key="`${item.status}-${item.label}`">
            <h4>HTTP {{ item.status }} · {{ item.label }}</h4><pre class="api-panel__response">{{ json(item.body) }}</pre>
          </template>
        </template>
        <el-empty v-else description="从左侧选择一个接口开始调试"/>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useInboundCatalog, flattenFields, fieldSummary, json, authFields, authRequestExample, arrivalFields, arrivalRequest, arrivalResponse, AUTH_PATH, ARRIVAL_PATH } from './integrationContracts'
import type { CatalogEntry } from './integrationContracts'

interface DebugField { name: string; type: string; required: boolean; summary: string }
interface DebugExample { status: number; label: string; body: unknown }
interface DebugApi {
  key: string; section: string; name: string; method: string; path: string; enabled: boolean
  description: string; fieldRows: DebugField[]; example: unknown; examples: DebugExample[]
}

const route = useRoute(), router = useRouter()
const catalog = useInboundCatalog()
const filter = ref('')
const collapsed = reactive<Record<string, boolean>>({})
const selectedKey = ref(typeof route.query.api === 'string' ? route.query.api : '')

const token = ref(''), account = ref(''), password = ref(''), body = ref('')
const error = ref(''), result = ref(''), status = ref(0), sending = ref(false), issuing = ref(false)
let request: AbortController | undefined
let disposed = false
onUnmounted(() => { disposed = true; request?.abort(); account.value = password.value = token.value = '' })

// 与后端 /integration/interfaces/ 的 key 命名一致，便于从接口监控直接跳转调试。
function apiKeyOf(entry: CatalogEntry) {
  return entry.key === 'auth' ? 'unified-auth' : entry.key === 'arrival' ? 'purchase-arrivals'
    : entry.master ? `masterdata-${entry.master}` : ''
}

const apis = computed<DebugApi[]>(() => {
  const list: DebugApi[] = []
  for (const entry of catalog.groups) {
    const key = apiKeyOf(entry)
    if (!key) continue
    if (entry.key === 'auth') {
      list.push({
        key, section: entry.group, name: entry.name, method: 'POST', path: '/api/v1/integration/inbound/token/',
        enabled: !!catalog.authConfig.value?.enabled,
        description: '标准入站统一鉴权：用一套接口账号换取 90 天有效的 Bearer 令牌，供所有已启用的标准入站接口使用。',
        fieldRows: authFields.map(row => ({ name: row.field, type: row.type, required: row.required === '是', summary: row.description })),
        example: { account: 'mes-inbound-demo', password: '<替换为接口密码>' },
        examples: [
          { status: 200, label: '签发成功', body: { access_token: '<接口实际签发的令牌>', token_type: 'Bearer', expires_in: 7776000 } },
          { status: 401, label: '账号或密码不符', body: { code: 'invalid_service_credential', detail: '缺少或存在无效的标准入站服务凭证。' } },
        ],
      })
      continue
    }
    if (entry.key === 'arrival') {
      list.push({
        key, section: entry.group, name: entry.name, method: 'POST', path: '/api/v1/integration/mes/purchase-arrivals/',
        enabled: !!(catalog.authConfig.value?.enabled && catalog.receiverConfig.value?.enabled),
        description: '采购到货接收：按启用的物料与供应商编码匹配，接收成功后进入来料待取样；同一明细 ID 内容不同返回冲突。',
        fieldRows: arrivalFields.map(([name, required, summary]) => ({ name, type: 'string', required: required === '是', summary })),
        example: arrivalRequest,
        examples: [
          { status: 201, label: '首次接收', body: arrivalResponse(true) },
          { status: 200, label: '同一明细重复提交', body: arrivalResponse(false) },
          { status: 409, label: '同一明细 ID 内容不同', body: { code: 'external_id_conflict', detail: '此外部到货标识已使用，不能提交不同内容。' } },
        ],
      })
      continue
    }
    const contract = catalog.masterContractFor(entry)
    if (!contract) continue
    list.push({
      key, section: entry.group, name: `${contract.label}定义`, method: contract.method, path: contract.path,
      enabled: !!(catalog.authConfig.value?.enabled && catalog.masters.value?.[entry.master!]?.enabled),
      description: contract.description ?? '基础数据标准入站：使用稳定业务编码，只更新本接口创建且受管字段未被本地修改的记录。',
      fieldRows: flattenFields(contract.fields).map(field => ({ name: field.name, type: field.type, required: field.required, summary: fieldSummary(field) })),
      example: contract.request_example,
      examples: [...contract.response_examples, ...contract.error_examples],
    })
  }
  return list
})

const sections = computed(() => {
  const term = filter.value.trim().toLowerCase()
  const visible = apis.value.filter(api => !term || `${api.name} ${api.path} ${api.section}`.toLowerCase().includes(term))
  const grouped = new Map<string, DebugApi[]>()
  for (const api of visible) {
    const rows = grouped.get(api.section) ?? []
    rows.push(api); grouped.set(api.section, rows)
  }
  return [...grouped.entries()].map(([label, rows]) => ({ label, apis: rows }))
})

const current = computed(() => apis.value.find(api => api.key === selectedKey.value))
const isAuth = computed(() => current.value?.path === AUTH_PATH)

function toggleSection(label: string) { collapsed[label] = !collapsed[label] }
function fillExample() { body.value = JSON.stringify(current.value?.example ?? {}, null, 2) }
function select(key: string) {
  selectedKey.value = key
  error.value = ''; result.value = ''; status.value = 0
  fillExample()
  void router.replace({ name: 'integration-debug', query: { api: key } })
}

watch(() => current.value?.key, () => { error.value = ''; result.value = ''; status.value = 0; fillExample() })
watch(() => route.query.api, value => { if (typeof value === 'string' && value && value !== selectedKey.value) select(value) })

function messageOf(e: unknown, fallback: string) {
  const body = (e as { response?: { data?: unknown } } | null)?.response?.data
  if (body && typeof body === 'object') {
    const data = body as Record<string, unknown>
    for (const key of ['detail', 'msg', 'non_field_errors']) {
      const value = data[key]
      if (typeof value === 'string' && value) return value
      if (Array.isArray(value) && typeof value[0] === 'string') return value[0]
    }
    for (const [name, value] of Object.entries(data)) {
      if (name === 'code') continue
      if (typeof value === 'string' && value) return value
      if (Array.isArray(value) && typeof value[0] === 'string') return `${name}：${value[0]}`
    }
  }
  return fallback
}

async function issueToken() {
  if (!account.value || !password.value) { error.value = '请填写接口账号和密码后再取令牌。'; return }
  issuing.value = true; error.value = ''
  try {
    const response = await fetch(AUTH_PATH.replace('POST ', ''), {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ account: account.value, password: password.value }),
    })
    const payload = await response.json().catch(() => null)
    if (response.status !== 200 || typeof payload?.access_token !== 'string') {
      error.value = messageOf({ response: { data: payload } }, '取令牌失败，请检查账号密码或统一鉴权是否启用。')
      return
    }
    token.value = payload.access_token
    ElMessage.success('已获取令牌，有效期 90 天')
  } catch { error.value = '取令牌请求未能完成，请检查 QMS 连接。' }
  finally { issuing.value = false }
}

async function send() {
  const api = current.value
  if (!api || sending.value || !api.enabled) return
  error.value = ''; status.value = 0; result.value = ''
  let payload: unknown
  if (isAuth.value) {
    if (!account.value || !password.value) { error.value = '请填写接口账号和密码。'; return }
    payload = { account: account.value, password: password.value }
  } else {
    if (!token.value.trim()) { error.value = '请填写统一鉴权签发的 Bearer 令牌，或先用接口账号取令牌。'; return }
    try { payload = JSON.parse(body.value) } catch { error.value = '请求体不是有效 JSON。'; return }
    if (typeof payload !== 'object' || payload === null || Array.isArray(payload)) { error.value = '请求体必须是 JSON 对象。'; return }
    try { await ElMessageBox.confirm('将向当前 QMS 环境发送真实请求，成功时可能新增或修改业务数据。确定继续？', '确认调试', { type: 'warning', confirmButtonText: '确认发送', cancelButtonText: '取消' }) }
    catch { return }
  }
  sending.value = true
  try {
    request = new AbortController()
    const headers: Record<string, string> = { 'Content-Type': 'application/json' }
    if (!isAuth.value) headers.Authorization = `Bearer ${token.value.trim()}`
    const response = await fetch(api.path, { method: api.method, headers, body: JSON.stringify(payload), credentials: 'omit', redirect: 'error', cache: 'no-store', signal: request.signal })
    status.value = response.status
    const data: unknown = await response.json().catch(() => null)
    result.value = data === null ? '响应不是 JSON。' : JSON.stringify(data, null, 2)
  } catch { if (!disposed) error.value = '请求未能完成，请检查 QMS 连接。' }
  finally { if (!disposed) sending.value = false; request = undefined }
}

onMounted(async () => {
  await catalog.load()
  if (!selectedKey.value) {
    const first = apis.value[0]
    if (first) select(first.key)
  } else { fillExample() }
})
</script>

<style scoped>
/* Hallmark · shape: app screen · genre: API debugging console · theme: inherited tokens · signature: left API tree + right request/response */
.api-debug { min-width: 0; display: flex; flex-direction: column; }
.page-head { padding: 12px 16px 0; }
h1 { margin: 0; font-size: var(--el-font-size-large); }
.debug-layout { flex: 1; min-height: 0; display: grid; grid-template-columns: 268px minmax(0, 1fr); gap: 12px; padding: 12px 16px 16px; }
.api-nav { display: flex; flex-direction: column; min-height: 0; border: 1px solid var(--el-border-color-light); border-radius: 4px; background: var(--el-bg-color); }
.api-nav__search { padding: 8px; border-bottom: 1px solid var(--el-border-color-lighter); }
.api-nav__section { padding: 4px 6px; }
.api-nav__group { width: 100%; display: flex; justify-content: space-between; align-items: center; border: 0; background: none; cursor: pointer; padding: 6px 6px; color: var(--el-text-color-regular); font-weight: 600; font-size: 13px; }
.api-nav__count { color: var(--el-text-color-secondary); font-weight: 400; }
.api-nav__item { width: 100%; display: flex; justify-content: space-between; align-items: center; gap: 8px; border: 0; background: none; cursor: pointer; padding: 6px 8px; border-radius: 4px; color: var(--el-text-color-regular); text-align: left; font-size: 13px; }
.api-nav__item:hover { background: var(--el-fill-color-light); }
.api-nav__item.is-active { background: var(--el-color-primary-light-9); color: var(--el-color-primary); }
.api-nav__name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.api-nav__empty { padding: 12px; color: var(--el-text-color-secondary); font-size: 12px; }
.api-panel { min-width: 0; overflow-y: auto; padding-right: 4px; }
.api-panel__head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.api-panel__head h2 { margin: 0 0 4px; font-size: var(--el-font-size-medium); }
.api-panel__path { margin: 0; display: flex; align-items: center; gap: 8px; }
.api-panel__path code { font-size: 13px; }
.api-panel__desc { margin: 10px 0 6px; }
.api-panel__hint { margin: 6px 0 10px; color: var(--el-text-color-secondary); font-size: 12px; }
.api-panel__request { margin-top: 12px; }
.api-panel__request-head { display: flex; align-items: center; justify-content: space-between; }
.api-panel__error { margin-top: 8px; }
.api-panel__response { margin: 4px 0 12px; padding: 10px; white-space: pre-wrap; overflow-wrap: anywhere; background: var(--el-fill-color-light); border-radius: 4px; font-size: 12px; }
.token-row { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto; gap: 8px; width: 100%; }
h3 { margin: 12px 0 6px; font-size: 13px; }
h4 { margin: 10px 0 2px; font-size: 12px; color: var(--el-text-color-secondary); }
@media (max-width: 900px) { .debug-layout { grid-template-columns: minmax(0, 1fr); } }
</style>