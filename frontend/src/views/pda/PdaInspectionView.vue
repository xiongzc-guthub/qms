<script setup lang="ts">
/**
 * PDA 来料质量检验（移动端独立页面）
 *
 * 设计约束（与任务要求一一对应）：
 * 1. 360px 触控优先，最小可点区域 44px，字号不小于 14px。
 * 2. 复用 /qc/incoming/inspections/ 接口，按项目类型提交对应字段。
 * 3. 取单两种方式：扫码/手输（走 search 关键词）与待定列表点选。
 *    - 多条命中时一律不自动选，必须用户自己点。
 *    - 无检验授权时不自行补权限，交给路由守卫按 meta.pdaMenu 处理。
 * 4. 数值输入用 inputmode="decimal"，扫码/关键词用 inputmode="search"，唤起手机键盘。
 * 5. 切换样本前若有未保存改动，二次确认，避免误触丢失。
 * 6. 重录已保存样本必须填原因（与后端规则一致）。
 * 7. 只有接口返回成功才刷新界面状态，不做乐观更新。
 * 8. 完结按钮防重：busy 期间禁用 + 二次确认 + 确认后再校验一次前置条件。
 * 9. 已完结只读，所有输入与按钮禁用。
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import request, { unwrapDetail } from '@/api/request'
import type { InspectionAttachmentScope } from '@/api/inspectionAttachments'
import InspectionAttachmentDialog from '@/components/InspectionAttachmentDialog.vue'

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
interface SavedReading extends Reading {
  result: Outcome
}
type SubmittedReading = { value: string; result?: never } | { value?: never; result: Outcome } | SavedReading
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
interface Detail extends Inspection {
  methods: Method[]
}
interface Envelope<T> {
  code: number
  msg?: string
  data: T
}
interface InspectionPage {
  records: Inspection[]
  total: number
}

const PAGE_SIZE = 10

const route = useRoute()
const router = useRouter()

/* ---------- 列表与取单 ---------- */
const keyword = ref('')
const appliedKeyword = ref('')
const rows = ref<Inspection[]>([])
const page = ref(1)
const total = ref(0)
const listLoading = ref(false)
const listError = ref('')
const searched = ref(false)
/** 扫码/关键词命中的候选：命中多条时只展示，不自动选 */
const candidates = ref<Inspection[]>([])

/* ---------- 单据详情 ---------- */
const detail = ref<Detail | null>(null)
const detailLoading = ref(false)
const detailError = ref('')

/* ---------- 当前编辑位置 ---------- */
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
const locked = computed(() => !!detail.value && detail.value.status !== 'PENDING')
const sampleIndex = computed(() => method.value?.samples.findIndex((entry) => entry.id === sampleId.value) ?? -1)

/** 后端要求：已保存过的样本再改必须给原因 */
const reentry = computed(() => !!sample.value && (isOutcome(sample.value.result) || !!sample.value.recorded_at))

/** 当前样本是否有未保存改动（用于切换拦截） */
const dirty = computed(() => {
  if (!sample.value) return false
  if (reason.value.trim()) return true
  return (method.value?.items ?? []).some((item) => {
    const current = draft.value[item.id]
    const saved = sample.value?.results?.[item.id]
    return (item.value_type !== 'SELECT' && (current?.value ?? '') !== (saved?.value ?? '')) ||
      (item.value_type !== 'NUMERIC' && (current?.result ?? '') !== (saved?.result ?? ''))
  })
})

const sampleTotal = computed(() => detail.value?.methods.reduce((count, entry) => count + entry.samples.length, 0) ?? 0)
const sampleRecorded = computed(() => detail.value?.methods.reduce((count, entry) => count + savedCount(entry), 0) ?? 0)

/** 可完结：未锁定、每个方法都有项目与样本、且全部样本已判定 */
const mayComplete = computed(() => {
  if (locked.value || !detail.value?.methods.length) return false
  return detail.value.methods.every((entry) =>
    entry.items.length > 0 && entry.samples.length > 0 &&
    entry.samples.length === entry.sample_count &&
    savedCount(entry) === entry.samples.length)
})

const completionHint = computed(() => {
  if (locked.value) return '该质检单已完结，仅供查看。'
  if (!detail.value?.methods.length) return '该单据没有检查方法，无法完结。'
  if (mayComplete.value) return '全部样本已保存，可确认完结。'
  return `还有 ${sampleTotal.value - sampleRecorded.value} 个样本未保存，全部保存后方可完结。`
})

const formatter = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'short', timeStyle: 'short', hour12: false })

function isOutcome(value: unknown): value is Outcome {
  return value === 'OK' || value === 'NG'
}
function savedCount(entry: Method) {
  return entry.samples.filter((item) => isOutcome(item.result)).length
}
function statusLabel(result?: string) {
  return isOutcome(result) ? result : '待定'
}
function statusClass(result?: string) {
  return result === 'OK' ? 'is-ok' : result === 'NG' ? 'is-ng' : 'is-pending'
}
function show(value: string | number | null | undefined) {
  return value === '' || value == null ? '—' : String(value)
}
function formatTime(value: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : formatter.format(date)
}
function limitText(item: InspectItem) {
  if (item.value_type !== 'NUMERIC' || (item.lower_limit == null && item.upper_limit == null)) return ''
  const low = item.lower_limit == null ? '' : String(item.lower_limit)
  const high = item.upper_limit == null ? '' : String(item.upper_limit)
  if (low && high) return `${low} ~ ${high}`
  if (high) return `≤ ${high}`
  return `≥ ${low}`
}

function savedNumericOutcome(itemId: number): Outcome | undefined {
  const saved = sample.value?.results?.[itemId]
  // 数值判定以服务器已保存的结果为准，修改后不沿用旧结论。
  if (saved?.value === draft.value[itemId]?.value && isOutcome(saved?.result)) return saved.result
}

function isMeasurement(value: string): boolean {
  if (!/^[+-]?(?:\d+(?:\.\d{0,6})?|\.\d{1,6})$/.test(value)) return false
  const [whole = ''] = value.replace(/^[+-]/, '').split('.')
  return whole.replace(/^0+/, '').length <= 13
}

function errorText(error: unknown, fallback: string): string {
  const body = (error as { response?: { data?: unknown } } | null)?.response?.data
  function message(value: unknown): string | undefined {
    if (typeof value === 'string' && value.trim() && !value.trimStart().startsWith('<')) return value
    if (Array.isArray(value)) return value.map(message).filter(Boolean).join('；') || undefined
    if (value && typeof value === 'object') return Object.values(value).map(message).filter(Boolean).join('；') || undefined
    return undefined
  }
  if (body && typeof body === 'object') {
    const data = body as { msg?: unknown; detail?: unknown; data?: unknown }
    return message(data.data) || message(data.detail) || message(data.msg) || message(body) || fallback
  }
  return message(body) || fallback
}

/* ---------- 取单：列表 ---------- */
async function loadRows() {
  listAbort?.abort()
  const job = new AbortController()
  listAbort = job
  listLoading.value = true
  listError.value = ''
  try {
    // 只取待定单（PDA 录入场景），已完结单通过关键词单独查询
    const response = await request.get<unknown, Envelope<InspectionPage>>(endpoint, {
      signal: job.signal,
      params: {
        page: page.value,
        pageSize: PAGE_SIZE,
        search: appliedKeyword.value || undefined,
        status: appliedKeyword.value ? undefined : 'PENDING',
        include_completed: appliedKeyword.value ? '1' : undefined,
      },
    })
    if (job.signal.aborted) return
    if (!Array.isArray(response.data?.records)) throw new Error('bad page')
    rows.value = response.data.records
    total.value = response.data.total
  } catch (error) {
    if (!job.signal.aborted) listError.value = errorText(error, '待检列表加载失败，请重试。')
  } finally {
    if (!job.signal.aborted) listLoading.value = false
  }
}

function searchByKeyword() {
  const term = keyword.value.trim()
  if (!term) {
    listError.value = '请先扫码或输入质检单号 / 采购单号。'
    return
  }
  appliedKeyword.value = term
  page.value = 1
  searched.value = true
  void loadRows()
}

function resetSearch() {
  keyword.value = ''
  appliedKeyword.value = ''
  rows.value = []
  total.value = 0
  page.value = 1
  searched.value = false
  listError.value = ''
  void loadRows()
}

function changePage(next: number) {
  if (next < 1 || next > maxPage.value || next === page.value) return
  page.value = next
  void loadRows()
}
const maxPage = computed(() => Math.max(1, Math.ceil(total.value / PAGE_SIZE)))

/* ---------- 取单：选中单据 ---------- */
async function openInspection(row: Inspection) {
  if (busy.value) return
  void router.replace({ query: { ...route.query, inspection: String(row.id) } })
}

function resetDraft() {
  draft.value = Object.fromEntries((method.value?.items ?? []).map(({ id, value_type }) => {
    const saved = sample.value?.results?.[id]
    return [id, {
      value: value_type === 'SELECT' ? '' : (saved?.value ?? ''),
      result: value_type === 'NUMERIC' ? '' : (saved?.result ?? ''),
    }]
  }))
  reason.value = ''
  saveError.value = ''
  invalidItemId.value = undefined
}

function assignDetail(payload: Detail, keepSelection = false) {
  if (!Array.isArray(payload?.methods)) throw new Error('bad detail')
  detail.value = payload
  methodId.value = (keepSelection ? payload.methods.find((entry) => entry.id === methodId.value) : undefined)?.id
    ?? payload.methods[0]?.id
  sampleId.value = (keepSelection ? method.value?.samples.find((entry) => entry.id === sampleId.value) : undefined)?.id
    ?? method.value?.samples[0]?.id
  resetDraft()
}

async function loadDetail(rawId: unknown) {
  detailAbort?.abort()
  detail.value = null
  detailError.value = ''
  detailLoading.value = false
  methodId.value = undefined
  sampleId.value = undefined
  resetDraft()
  if (rawId == null) return
  const id = Number(rawId)
  if (typeof rawId !== 'string' || !/^\d+$/.test(rawId) || !Number.isSafeInteger(id) || id < 1) {
    detailError.value = '链接中的质检单编号无效，请重新选择。'
    return
  }
  const job = new AbortController()
  detailAbort = job
  detailLoading.value = true
  try {
    const response = await request.get<unknown, Envelope<Detail>>(`${endpoint}${id}/`, { signal: job.signal })
    if (!job.signal.aborted) assignDetail(unwrapDetail<Detail>(response))
  } catch (error) {
    if (!job.signal.aborted) {
      detailError.value = errorText(error, '质检单加载失败，可能已不存在或你无权查看。')
    }
  } finally {
    if (!job.signal.aborted) detailLoading.value = false
  }
}

watch(() => route.query.inspection, (id) => { void loadDetail(id) }, { immediate: true })
onMounted(() => { void loadRows() })
onBeforeUnmount(() => {
  alive = false
  listAbort?.abort()
  detailAbort?.abort()
})

/* ---------- 未保存提醒 ---------- */
function beforeUnload(event: BeforeUnloadEvent) {
  if (!dirty.value && !busy.value) return
  event.preventDefault()
  event.returnValue = ''
}
onMounted(() => window.addEventListener('beforeunload', beforeUnload))
onBeforeUnmount(() => window.removeEventListener('beforeunload', beforeUnload))
onBeforeRouteLeave((to) => {
  if (to.path === '/login' && !localStorage.getItem('qms_token')) return true
  return confirmDiscard('离开来料质量检验')
})
onBeforeRouteUpdate((to, from) => to.query.inspection === from.query.inspection || confirmDiscard('切换质检单'))

async function confirmDiscard(action: string) {
  if (busy.value) return false
  if (!dirty.value) return true
  try {
    await ElMessageBox.confirm('当前样本有未保存的录入，离开后将丢失。', action, {
      confirmButtonText: '放弃并离开',
      cancelButtonText: '继续录入',
      type: 'warning',
      confirmButtonClass: 'pda-confirm-danger',
      customClass: 'pda-inspection-confirm',
      closeOnClickModal: false,
    })
    return true
  } catch {
    return false
  }
}

/* ---------- 切换方法 / 样本 ---------- */
async function selectMethod(id: number) {
  if (id === methodId.value || busy.value) return
  if (!(await confirmDiscard('切换检查方法'))) return
  methodId.value = id
  sampleId.value = method.value?.samples[0]?.id
  resetDraft()
}

async function selectSample(id: number) {
  if (id === sampleId.value || busy.value) return
  if (!(await confirmDiscard('切换样本'))) return
  sampleId.value = id
  resetDraft()
}

async function goRelativeSample(step: number) {
  const list = method.value?.samples ?? []
  const next = list[sampleIndex.value + step]
  if (!next) return
  await selectSample(next.id)
}

function openAttachments(item: InspectItem) {
  if (busy.value || !detail.value || !sample.value) return
  attachmentTarget.value = { inspectionId: detail.value.id, sampleId: sample.value.id, itemId: item.id,
    sampleNumber: sample.value.number, itemName: item.name }
  attachmentVisible.value = true
}
watch([() => route.path, () => detail.value?.id, methodId, sampleId], () => { attachmentVisible.value = false })

/* ---------- 录入 ---------- */
function pickResult(itemId: number, result: Outcome) {
  if (locked.value) return
  const current = draft.value[itemId] ?? { value: '', result: '' as const }
  draft.value = { ...draft.value, [itemId]: { value: current.value, result } }
}

function onValue(itemId: number, value: string) {
  if (locked.value) return
  const current = draft.value[itemId] ?? { value: '', result: '' as const }
  draft.value = { ...draft.value, [itemId]: { value, result: current.result } }
}

/* ---------- 保存（成功才承认） ---------- */
async function saveSample() {
  if (busy.value || locked.value || !detail.value || !sample.value || !method.value?.items.length) return
  const id = detail.value.id
  const target = sample.value.id
  saveError.value = ''
  invalidItemId.value = undefined

  const results: Record<number, SubmittedReading> = {}
  for (const item of method.value.items) {
    const entry = draft.value[item.id]
    const value = entry?.value.trim() ?? ''
    const result = entry?.result
    if (item.value_type === 'NUMERIC') {
      if (item.lower_limit == null && item.upper_limit == null) {
        saveError.value = `「${item.name}」未设置判定上下限，无法自动判定。`
      } else if (!isMeasurement(value)) {
        saveError.value = `请填写「${item.name}」的有效数值（整数最多 13 位，小数最多 6 位）。`
      } else {
        results[item.id] = { value }
        continue
      }
    } else if (item.value_type === 'SELECT') {
      if (isOutcome(result)) {
        results[item.id] = { result }
        continue
      }
      saveError.value = `请选择「${item.name}」的 OK 或 NG 判定。`
    } else if (item.value_type === 'TEXT') {
      if (value && isOutcome(result)) {
        results[item.id] = { value, result }
        continue
      }
      saveError.value = `请填写「${item.name}」的实测描述，并选择 OK 或 NG。`
    } else {
      saveError.value = `「${item.name}」的判定方式无效，无法保存。`
    }
    invalidItemId.value = item.id
    return
  }

  const reentryReason = reason.value.trim()
  if (reentry.value && !reentryReason) {
    saveError.value = '重录已保存的样本，必须填写重录原因。'
    return
  }

  busy.value = true
  try {
    const response = await request.put<unknown, Envelope<Detail>>(`${endpoint}${id}/samples/${target}/`, {
      results,
      ...(reentryReason ? { reason: reentryReason } : {}),
    })
    if (!alive) return
    assignDetail(unwrapDetail<Detail>(response), true)
    ElMessage.success('样本结果已保存')
  } catch (error) {
    if (alive) saveError.value = errorText(error, '保存失败，录入内容已保留，请重试。')
  } finally {
    if (alive) busy.value = false
  }
}

/* ---------- 完结（防重 + 只认后端成功） ---------- */
async function completeInspection() {
  if (busy.value || !mayComplete.value || dirty.value || !detail.value) return
  const id = detail.value.id
  const snapshotStatus = detail.value.status

  try {
    await ElMessageBox.confirm(
      '完结后将按已保存结果生成总判定，时间与结论写入后不能再重录样本。是否确认完结？',
      '确认完结',
      { confirmButtonText: '确认完结', cancelButtonText: '再检查一下', type: 'warning',
        customClass: 'pda-inspection-confirm', closeOnClickModal: false },
    )
  } catch {
    return
  }

  // 弹窗等待期间状态可能被别处改动，确认后再校验一次
  if (!alive || busy.value || !mayComplete.value || dirty.value || detail.value?.id !== id) return
  if (detail.value.status !== snapshotStatus) {
    saveError.value = '单据状态已变化，请刷新后再试。'
    return
  }

  busy.value = true
  saveError.value = ''
  try {
    const response = await request.post<unknown, Envelope<Detail>>(`${endpoint}${id}/complete/`, {})
    if (!alive) return
    assignDetail(unwrapDetail<Detail>(response), true)
    ElMessage.success(`检验已完结，总判定：${statusLabel(detail.value?.status)}`)
    void loadRows()
  } catch (error) {
    if (alive) saveError.value = errorText(error, '完结失败，请确认所有样本均已保存。')
  } finally {
    if (alive) busy.value = false
  }
}

/* ---------- 返回待检列表 ---------- */
async function backToList() {
  if (busy.value) return
  const query = { ...route.query }
  delete query.inspection
  void router.replace({ query })
}
</script>

<template>
  <div class="pda-inspection">
    <header v-if="detail || detailLoading || detailError" class="pda-head">
      <button class="pda-head__back" type="button" :disabled="busy" @click="backToList">
        <span aria-hidden="true">‹</span> 返回列表
      </button>
      <span v-if="detail" class="pda-head__context">质检单详情</span>
    </header>

    <!-- ============ 一、取单 ============ -->
    <section v-if="!detail && !detailLoading" class="pda-card pda-card--search" aria-label="扫码或查询取单">
      <h2 class="pda-card__title">扫码 / 输入单号</h2>
      <form class="pda-scan" @submit.prevent="searchByKeyword">
        <input
          v-model="keyword"
          class="pda-input"
          type="search"
          inputmode="search"
          enterkeyhint="search"
          autocomplete="off"
          placeholder="扫质检单号或输入采购单号"
          aria-label="质检单号或采购单号"
        />
        <button class="pda-btn pda-btn--primary" type="submit">
          查询
        </button>
      </form>

      <p v-if="listError" class="pda-alert" role="alert">{{ listError }}</p>
    </section>

    <!-- ============ 二、待定列表 ============ -->
    <section v-if="!detail && !detailLoading" class="pda-card pda-card--list" aria-label="待检质检单列表" :aria-busy="listLoading">
      <div class="pda-card__head pda-section-bar">
        <h2 class="pda-card__title">{{ searched ? '查询结果（含已完结）' : '待定质检单' }}</h2>
        <button v-if="searched" class="pda-link" type="button" @click="resetSearch">清除筛选</button>
        <span v-else-if="!listLoading" class="pda-section-meta">{{ total }} 条</span>
      </div>

      <p v-if="listLoading && !rows.length" class="pda-hint">加载中…</p>
      <p v-else-if="!rows.length && !listError" class="pda-empty">
        {{ searched ? '没有匹配的质检单，请核对单号。' : '没有待定质检单。可扫码或输入单号查询。' }}
      </p>

      <ul v-if="rows.length" class="pda-list">
        <li v-for="row in rows" :key="row.id">
          <button class="pda-item" type="button" :disabled="busy" @click="openInspection(row)">
            <span class="pda-item__top">
              <span class="pda-item__no">{{ row.number }}</span>
              <span class="pda-tag" :class="statusClass(row.status)">{{ statusLabel(row.status) }}</span>
            </span>
            <span class="pda-item__material">{{ show(row.material_name) }}</span>
            <span class="pda-item__line"><span>物料编码</span><span>{{ show(row.material_code) }}</span></span>
            <span class="pda-item__line"><span>采购单</span><span>{{ show(row.po_number) }}</span></span>
            <span class="pda-item__line"><span>批次</span><span>{{ show(row.lot_no) }}</span></span>
            <span class="pda-item__line"><span>供方</span><span>{{ show(row.supplier_code) }}</span></span>
            <span class="pda-item__foot"><span>到货 {{ show(row.received_qty) }} 件</span><span>取样 {{ formatTime(row.sampled_at) }}</span></span>
          </button>
        </li>
      </ul>

      <nav v-if="total > PAGE_SIZE" class="pda-pager" aria-label="翻页">
        <button class="pda-btn" type="button" :disabled="page <= 1 || listLoading" @click="changePage(page - 1)">
          上一页
        </button>
        <span class="pda-pager__info">{{ page }} / {{ maxPage }}（共 {{ total }} 条）</span>
        <button class="pda-btn" type="button" :disabled="page >= maxPage || listLoading" @click="changePage(page + 1)">
          下一页
        </button>
      </nav>
    </section>

    <!-- ============ 三、加载/错误 ============ -->
    <section v-if="detailLoading" class="pda-card">
      <p class="pda-hint">质检单加载中…</p>
    </section>
    <section v-if="detailError" class="pda-card">
      <p class="pda-alert" role="alert">{{ detailError }}</p>
      <button class="pda-btn" type="button" @click="backToList">返回待检列表</button>
    </section>

    <!-- ============ 四、单据录入 ============ -->
    <template v-if="detail">
      <section class="pda-card pda-card--document" aria-label="单据信息">
        <div class="pda-card__head pda-section-bar">
          <h2 class="pda-card__title">{{ detail.number }}</h2>
          <span class="pda-tag" :class="statusClass(detail.status)">{{ statusLabel(detail.status) }}</span>
        </div>
        <dl class="pda-meta">
          <div><dt>物料</dt><dd><strong>{{ show(detail.material_name) }}</strong><span class="pda-meta__sub">{{ show(detail.material_code) }}</span></dd></div>
          <div><dt>采购单</dt><dd>{{ show(detail.po_number) }}</dd></div>
          <div><dt>批次</dt><dd>{{ show(detail.lot_no) }}</dd></div>
          <div><dt>供应商</dt><dd>{{ show(detail.supplier_name) }}<span class="pda-meta__sub">{{ show(detail.supplier_code) }}</span></dd></div>
          <div><dt>到货数量</dt><dd>{{ show(detail.received_qty) }}</dd></div>
          <div><dt>取样时间</dt><dd>{{ formatTime(detail.sampled_at) }}</dd></div>
          <div v-if="detail.completed_at"><dt>完结时间</dt><dd>{{ formatTime(detail.completed_at) }}</dd></div>
        </dl>
        <p v-if="locked" class="pda-banner pda-banner--locked" :class="statusClass(detail.status)">
          该单据已完结（总判定 {{ statusLabel(detail.status) }}），只能查看，不能修改。
        </p>
      </section>

      <!-- 方法 -->
      <section class="pda-card pda-card--method" aria-label="检查方法">
        <div class="pda-card__head pda-section-bar">
          <h2 class="pda-card__title">检查方法</h2>
        </div>
        <div class="pda-tabs" role="tablist" aria-label="切换检查方法">
          <button
            v-for="entry in detail.methods"
            :key="entry.id"
            class="pda-tab"
            :class="{ 'is-active': entry.id === methodId }"
            type="button"
            role="tab"
            :aria-selected="entry.id === methodId"
            :disabled="busy"
            @click="selectMethod(entry.id)"
          >
            <span class="pda-tab__name">{{ entry.method_name }}</span>
            <span class="pda-tab__meta">
              <span>{{ savedCount(entry) }}/{{ entry.samples.length }} 已录</span>
              <span :class="statusClass(entry.result)">{{ statusLabel(entry.result) }}</span>
            </span>
          </button>
        </div>
      </section>

      <!-- 样本 -->
      <section v-if="method" class="pda-card pda-card--samples" aria-label="样本选择">
        <div class="pda-card__head pda-section-bar">
          <h2 class="pda-card__title">样本</h2>
          <span class="pda-section-meta">本方法 {{ savedCount(method) }} / {{ method.samples.length }} 已录</span>
        </div>
        <div class="pda-samples">
          <button
            v-for="entry in method.samples"
            :key="entry.id"
            class="pda-sample"
            :class="[{ 'is-active': entry.id === sampleId, 'is-done': isOutcome(entry.result) }, statusClass(entry.result)]"
            type="button"
            :aria-pressed="entry.id === sampleId"
            :disabled="busy"
            @click="selectSample(entry.id)"
          >
            <span class="pda-sample__no">{{ entry.number }}</span>
            <span class="pda-sample__state">{{ isOutcome(entry.result) ? entry.result : '未录' }}</span>
          </button>
        </div>
        <nav class="pda-sample-nav">
          <button class="pda-btn" type="button" :disabled="busy || sampleIndex <= 0" @click="goRelativeSample(-1)">
            ‹ 上一样本
          </button>
          <button
            class="pda-btn"
            type="button"
            :disabled="busy || sampleIndex < 0 || sampleIndex >= (method.samples.length - 1)"
            @click="goRelativeSample(1)"
          >
            下一样本 ›
          </button>
        </nav>
      </section>

      <!-- 点检项录入 -->
      <section v-if="method && sample" class="pda-card pda-card--readings" aria-label="点检录入">
        <div class="pda-card__head pda-section-bar">
          <h2 class="pda-card__title">样本 {{ sample.number }} 点检</h2>
          <span class="pda-section-meta">{{ method.items.length }} 项</span>
        </div>

        <p v-if="locked" class="pda-hint">已完结，以下为只读结果。</p>
        <p v-else-if="reentry" class="pda-banner pda-banner--warn">
          该样本已保存过，修改后需要填写重录原因。
        </p>

        <div
          v-for="item in method.items"
          :key="item.id"
          class="pda-field"
          :class="{ 'is-invalid': item.id === invalidItemId }"
        >
          <div class="pda-field__head">
            <span class="pda-field__name">{{ item.name }}</span>
            <span v-if="item.is_key" class="pda-tag pda-tag--key">关键</span>
            <button class="pda-link pda-field__attachments" type="button" :disabled="busy" :aria-label="`${item.name}附件`" @click="openAttachments(item)">附件</button>
          </div>
          <p class="pda-field__std">
            标准：{{ show(item.standard) }}
            <template v-if="limitText(item)">（{{ limitText(item) }} {{ item.unit }}）</template>
            <template v-else-if="item.unit">（{{ item.unit }}）</template>
          </p>
          <p v-if="item.category_name || item.tool" class="pda-field__details">
            <span v-if="item.category_name">类别：{{ item.category_name }}</span>
            <span v-if="item.tool">工具：{{ item.tool }}</span>
          </p>

          <div class="pda-entry-row">
            <div v-if="item.value_type === 'NUMERIC' || item.value_type === 'TEXT'" class="pda-entry-cell">
              <span class="pda-entry-label">{{ item.value_type === 'NUMERIC' ? '实测值' : '实测描述' }}</span>
              <div class="pda-readout">
                <input
                  class="pda-input pda-input--value"
                  type="text"
                  maxlength="500"
                  :inputmode="item.value_type === 'NUMERIC' ? 'decimal' : 'text'"
                  :value="draft[item.id]?.value ?? ''"
                  :disabled="locked || busy"
                  :placeholder="item.value_type === 'NUMERIC' ? '录入数值' : '录入描述'"
                  :aria-label="`${item.name}${item.value_type === 'NUMERIC' ? '实测值' : '实测描述'}`"
                  :aria-invalid="item.id === invalidItemId || undefined"
                  @input="onValue(item.id, ($event.target as HTMLInputElement).value)"
                />
                <span v-if="item.unit" class="pda-unit">{{ item.unit }}</span>
              </div>
            </div>

            <div v-if="item.value_type === 'NUMERIC'" class="pda-entry-cell">
              <span class="pda-entry-label">自动判定</span>
              <div class="pda-auto-result" :aria-label="`${item.name}自动判定`" aria-live="polite">
                <span v-if="item.lower_limit == null && item.upper_limit == null && !savedNumericOutcome(item.id)" class="pda-tag is-ng">未配置上下限</span>
                <span v-else class="pda-tag" :class="statusClass(savedNumericOutcome(item.id))">
                  {{ savedNumericOutcome(item.id) ?? (locked ? '—' : '待自动判定') }}
                </span>
              </div>
            </div>

            <div v-else-if="item.value_type === 'SELECT' || item.value_type === 'TEXT'" class="pda-entry-cell">
              <span class="pda-entry-label">单项判定</span>
              <div
                class="pda-judge"
                role="group"
                :aria-label="`${item.name}单项判定`"
                :aria-invalid="item.id === invalidItemId && !draft[item.id]?.result || undefined"
              >
                <button
                  class="pda-judge__btn"
                  :class="{ 'is-picked is-ok': draft[item.id]?.result === 'OK' }"
                  type="button"
                  :disabled="locked || busy"
                  :aria-pressed="draft[item.id]?.result === 'OK'"
                  @click="pickResult(item.id, 'OK')"
                >
                  OK
                </button>
                <button
                  class="pda-judge__btn"
                  :class="{ 'is-picked is-ng': draft[item.id]?.result === 'NG' }"
                  type="button"
                  :disabled="locked || busy"
                  :aria-pressed="draft[item.id]?.result === 'NG'"
                  @click="pickResult(item.id, 'NG')"
                >
                  NG
                </button>
              </div>
            </div>
          </div>
        </div>

        <!-- 重录原因 -->
        <label v-if="!locked && reentry" class="pda-field">
          <span class="pda-field__name">重录原因（必填）</span>
          <input
            v-model="reason"
            class="pda-input"
            type="text"
            inputmode="text"
            maxlength="500"
            :disabled="busy"
            placeholder="请说明为什么修改已保存的结果"
            aria-label="重录原因"
          />
        </label>

        <p v-if="saveError" class="pda-alert" role="alert">{{ saveError }}</p>

        <button
          v-if="!locked"
          class="pda-btn pda-btn--primary pda-btn--block"
          type="button"
          :disabled="busy"
          @click="saveSample"
        >
          {{ busy ? '处理中…' : '保存样本' }}
        </button>
      </section>

      <!-- 完结 -->
      <section class="pda-card pda-card--completion" aria-label="完结">
        <div class="pda-card__head pda-section-bar">
          <h2 class="pda-card__title">总判定</h2>
          <span class="pda-tag" :class="statusClass(detail.status)">{{ statusLabel(detail.status) }}</span>
        </div>
        <p class="pda-completion__progress">整单 {{ sampleRecorded }} / {{ sampleTotal }} 个样本已录</p>
        <p class="pda-hint">{{ completionHint }}</p>
        <button
          v-if="!locked"
          class="pda-btn pda-btn--danger pda-btn--block"
          type="button"
          :disabled="busy || !mayComplete || dirty"
          @click="completeInspection"
        >
          {{ busy ? '处理中…' : '确认完结' }}
        </button>
        <p v-if="!locked && dirty" class="pda-hint">当前样本有未保存改动，请先保存再完结。</p>
      </section>
    </template>
    <InspectionAttachmentDialog v-if="attachmentTarget" v-model="attachmentVisible" :scope="attachmentTarget"
      :sample-number="attachmentTarget.sampleNumber" :item-name="attachmentTarget.itemName" :readonly="locked" camera />
  </div>
</template>

<style>
.pda-inspection-confirm { max-width: calc(100% - 28px); box-sizing: border-box; }
.pda-inspection-confirm .el-button { min-height: 44px; }
</style>

<style scoped>
.pda-inspection {
  box-sizing: border-box;
  width: 100%;
  max-width: 540px;
  margin-inline: auto;
  padding-bottom: 12px;
  color: var(--pda-ink);
  font-size: 15px;
  line-height: 1.45;
  overflow-wrap: anywhere;
}

.pda-inspection :is(button, input):focus-visible {
  outline: 2px solid var(--pda-focus);
  outline-offset: 2px;
  position: relative;
  z-index: 1;
}

.pda-head {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 10px;
  border-block: 1px solid var(--pda-line);
  background: var(--pda-surface);
}

.pda-head__back, .pda-link {
  min-height: 44px;
  padding: 0 4px;
  border: 0;
  background: transparent;
  color: var(--pda-blue-pressed);
  font: inherit;
  font-weight: 650;
  white-space: nowrap;
}
.pda-head__back span { margin-inline-end: 4px; }
.pda-head__context { color: var(--pda-muted); font-size: 13px; }

.pda-card {
  margin-top: 8px;
  border-block: 1px solid var(--pda-line);
  background: var(--pda-surface);
  padding: 0 10px 10px;
}
.pda-card--search { margin-top: 0; padding-top: 10px; }
.pda-card--list { padding-bottom: 0; }

.pda-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}
.pda-section-bar {
  min-height: 36px;
  margin-inline: -10px;
  padding: 0 10px;
  color: var(--pda-blue-pressed);
  background: var(--pda-tint);
  border-bottom: 1px solid var(--pda-line);
  border-inline-start: 3px solid var(--pda-blue);
}
.pda-card__title {
  min-width: 0;
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  overflow-wrap: anywhere;
}
.pda-card--search .pda-card__title { margin-bottom: 6px; }
.pda-section-meta { flex: 0 0 auto; font-size: 13px; font-variant-numeric: tabular-nums; }

.pda-scan, .pda-readout {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.pda-input {
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  min-height: 44px;
  padding: 0 8px;
  border: 1px solid var(--pda-line);
  border-radius: 3px;
  font: inherit;
  font-size: 16px; /* 避免触屏聚焦时缩放页面 */
  background: var(--pda-surface);
  color: var(--pda-ink);
}
.pda-input::placeholder { color: var(--pda-muted); }
.pda-input:disabled { opacity: 1; color: var(--pda-ink); background: var(--pda-bg); }
.pda-scan .pda-input, .pda-input--value { flex: 1 1 0; }

.pda-btn, .pda-judge__btn {
  box-sizing: border-box;
  min-height: 44px;
  padding: 0 10px;
  border: 1px solid var(--pda-line);
  border-radius: 3px;
  background: var(--pda-surface);
  color: var(--pda-ink);
  font: inherit;
  white-space: nowrap;
}
.pda-btn:disabled, .pda-head__back:disabled, .pda-tab:disabled, .pda-sample:disabled { opacity: .56; }
.pda-btn:not(:disabled), .pda-judge__btn:not(:disabled), .pda-head__back:not(:disabled), .pda-link,
.pda-tab:not(:disabled), .pda-sample:not(:disabled), .pda-item:not(:disabled) { cursor: pointer; }
.pda-btn--primary, .pda-btn--danger {
  border-color: var(--pda-blue);
  background: var(--pda-blue);
  color: var(--pda-on-blue);
  font-weight: 700;
}
.pda-btn--primary:not(:disabled):active, .pda-btn--danger:not(:disabled):active { background: var(--pda-blue-pressed); }
.pda-btn--block { display: block; width: 100%; margin-top: 8px; }
.pda-card--readings .pda-btn--primary {
  border-color: var(--pda-blue);
  background: var(--pda-surface);
  color: var(--pda-blue-pressed);
}
.pda-card--readings .pda-btn--primary:not(:disabled):active { background: var(--pda-tint); }
.pda-card--completion .pda-btn--danger { min-height: 48px; }

.pda-hint, .pda-alert, .pda-banner {
  margin: 6px 0 0;
  font-size: 13px;
  line-height: 1.45;
}
.pda-hint { color: var(--pda-muted); }
.pda-alert, .pda-banner { padding: 6px 8px; border-inline-start: 2px solid currentColor; }
.pda-alert { background: var(--pda-danger-bg); color: var(--pda-danger); }
.pda-banner--locked, .pda-banner--warn { background: var(--pda-warning-bg); color: var(--pda-warning); }
.pda-banner--locked.is-ng { background: var(--pda-danger-bg); color: var(--pda-danger); }
.pda-banner--locked.is-ok { background: var(--pda-success-bg); color: var(--pda-success); }
.pda-empty { margin: 0; padding: 18px 0; color: var(--pda-muted); text-align: center; }
.pda-card--list > .pda-hint { padding-bottom: 8px; }

.pda-list { margin: 0 -10px; padding: 0; list-style: none; }
.pda-list li + li { border-top: 1px solid var(--pda-line); }
.pda-item {
  display: block;
  width: 100%;
  padding: 8px 10px;
  border: 0;
  background: var(--pda-surface);
  text-align: left;
  color: var(--pda-ink);
  font: inherit;
  overflow-wrap: anywhere;
}
.pda-item:not(:disabled):is(:active, :focus-visible) { background: var(--pda-tint); }
.pda-item:focus-visible { outline-offset: -2px !important; }
.pda-item__top, .pda-item__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px 8px;
}
.pda-item__top { margin-bottom: 4px; }
.pda-item__no { min-width: 0; font-weight: 750; font-variant-numeric: tabular-nums; }
.pda-item__material { display: block; margin-bottom: 4px; font-weight: 650; }
.pda-item__line {
  display: grid;
  grid-template-columns: 62px minmax(0, 1fr);
  align-items: baseline;
  gap: 4px;
  font-size: 13px;
}
.pda-item__line > :first-child, .pda-item__foot { color: var(--pda-muted); }
.pda-item__foot { flex-wrap: wrap; margin-top: 4px; padding-top: 4px; border-top: 1px solid var(--pda-line); font-size: 13px; }

.pda-tag {
  flex: 0 0 auto;
  padding: 1px 6px;
  border: 1px solid currentColor;
  border-radius: 2px;
  font-size: 13px;
  font-weight: 650;
  line-height: 1.4;
}
.pda-tag.is-ok { background: var(--pda-success-bg); color: var(--pda-success); }
.pda-tag.is-ng { background: var(--pda-danger-bg); color: var(--pda-danger); }
.pda-tag.is-pending, .pda-tag--key { background: var(--pda-warning-bg); color: var(--pda-warning); }

.pda-meta { margin: 0; font-size: 14px; }
.pda-meta > div {
  display: grid;
  grid-template-columns: 70px minmax(0, 1fr);
  align-items: baseline;
  gap: 6px;
  padding: 4px 0;
  border-bottom: 1px solid var(--pda-line);
}
.pda-meta > div:last-child { border-bottom: 0; }
.pda-meta dt, .pda-meta__sub { color: var(--pda-muted); }
.pda-meta dd { min-width: 0; margin: 0; }
.pda-meta__sub { display: block; font-size: 13px; }

.pda-tabs {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 126px), 1fr));
  gap: 5px;
  max-height: 172px;
  overflow: auto;
  padding: 3px;
  margin: 4px -3px -3px;
}
.pda-tab, .pda-sample {
  min-width: 0;
  min-height: 44px;
  border: 1px solid var(--pda-line);
  border-radius: 3px;
  background: var(--pda-surface);
  color: var(--pda-ink);
  font: inherit;
  overflow-wrap: anywhere;
}
.pda-tab {
  display: grid;
  gap: 2px;
  align-content: center;
  padding: 5px 6px;
  text-align: left;
  border-block-end-width: 2px;
}
.pda-tab.is-active { border-block-end-color: var(--pda-blue); background: var(--pda-tint); }
.pda-tab__name { min-width: 0; font-size: 14px; font-weight: 650; }
.pda-tab__meta {
  display: flex;
  justify-content: space-between;
  gap: 4px;
  color: var(--pda-muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.pda-tab__meta .is-ok, .pda-sample.is-ok .pda-sample__state { color: var(--pda-success); }
.pda-tab__meta .is-ng, .pda-sample.is-ng .pda-sample__state { color: var(--pda-danger); }

.pda-samples {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(44px, 1fr));
  gap: 5px;
  max-height: 156px;
  overflow: auto;
  padding: 3px;
  margin: 4px -3px 0;
}
.pda-sample { display: grid; align-content: center; justify-items: center; line-height: 1.2; padding: 2px 1px; }
.pda-sample.is-ok { background: var(--pda-success-bg); }
.pda-sample.is-ng { background: var(--pda-danger-bg); }
.pda-sample.is-active { border-color: var(--pda-blue); box-shadow: inset 0 0 0 1px var(--pda-blue); }
.pda-sample.is-active.is-pending { background: var(--pda-tint); }
.pda-sample__no { font-size: 14px; font-weight: 700; }
.pda-sample__state { margin-top: 2px; font-size: 12px; font-weight: 650; color: var(--pda-muted); }
.pda-sample-nav { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 5px; margin-top: 4px; }

.pda-field {
  display: block;
  margin: 0 -10px;
  padding: 8px 10px;
  border-bottom: 1px solid var(--pda-line);
}
.pda-field.is-invalid .pda-input { border-color: var(--pda-danger); }
.pda-field__head { display: flex; align-items: center; gap: 6px; }
.pda-field__name { min-width: 0; font-weight: 700; }
.pda-field__attachments { min-width: 44px; margin-inline-start: auto; }
.pda-field__attachments:disabled { opacity: .56; }
.pda-field__std, .pda-field__details {
  margin: 2px 0 5px;
  color: var(--pda-muted);
  font-size: 13px;
  line-height: 1.4;
}
.pda-field__details { display: flex; flex-wrap: wrap; column-gap: 10px; }
.pda-entry-row { display: grid; grid-template-columns: minmax(0, 1fr) minmax(92px, .75fr); column-gap: 10px; }
.pda-entry-cell { min-width: 0; }
.pda-auto-result { min-height: 44px; display: flex; align-items: center; }
.pda-field.is-invalid .pda-judge[aria-invalid='true'] .pda-judge__btn { border-color: var(--pda-danger); }
.pda-entry-label { display: block; margin-bottom: 2px; font-size: 13px; color: var(--pda-muted); }
.pda-readout { gap: 4px; }
.pda-unit { flex: 0 1 auto; max-width: 36%; color: var(--pda-muted); text-align: right; font-size: 13px; }
.pda-judge { display: grid; grid-template-columns: repeat(2, minmax(44px, 1fr)); gap: 4px; }
.pda-judge__btn { padding: 0 3px; font-size: 14px; font-weight: 700; }
.pda-judge__btn.is-picked.is-ok { border-color: var(--pda-success); color: var(--pda-success); background: var(--pda-success-bg); }
.pda-judge__btn.is-picked.is-ng { border-color: var(--pda-danger); color: var(--pda-danger); background: var(--pda-danger-bg); }
.pda-judge__btn.is-picked { box-shadow: inset 0 0 0 1px currentColor; }
.pda-judge__btn:disabled:not(.is-picked) { color: var(--pda-muted); background: var(--pda-bg); }
.pda-field > .pda-input { margin-top: 4px; }

.pda-completion__progress { margin: 6px 0 0; font-size: 14px; font-weight: 650; }
.pda-pager {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 4px;
  padding: 6px 0;
  border-top: 1px solid var(--pda-line);
}
.pda-pager__info { color: var(--pda-muted); font-size: 13px; text-align: center; }

@media (max-width: 360px) {
  .pda-entry-row { column-gap: 6px; }
  .pda-meta > div { grid-template-columns: 62px minmax(0, 1fr); }
}
</style>
