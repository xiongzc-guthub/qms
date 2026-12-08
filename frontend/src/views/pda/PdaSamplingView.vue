<template>
  <section class="pda-sampling" aria-labelledby="sampling-title">
    <header class="page-head">
      <h2 id="sampling-title">{{ !arrival ? '来料待取样' : arrival.inspection_id ? '查看取样结果' : reviewing ? '复核取样' : '核对批次并填写数量' }}</h2>
    </header>

    <form v-if="!arrival" class="scan-form" aria-label="查询采购到货" @submit.prevent="runSearch()">
      <label for="pda-arrival-code">扫描或输入</label>
      <div class="scan-row">
        <input id="pda-arrival-code" v-model="keyword" type="search" maxlength="200"
          autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="search" placeholder="采购单号 / 批次 / 物料 / 供应商编码"
          :disabled="searching" />
        <button type="submit" class="primary" :disabled="searching">{{ searching ? '查询中' : '查询' }}</button>
      </div>
      <button v-if="keyword || appliedKeyword" type="button" class="clear-filter" :disabled="searching" @click="clearFilter">清除筛选</button>
    </form>

    <div v-if="!arrival" class="search-results" :class="{ 'has-results': searching || searchError || hasSearched }" :aria-busy="searching">
      <p v-if="searchError" class="error" role="alert">{{ searchError }}</p>
      <p v-if="searching" role="status" class="hint">正在查询到货…</p>
      <template v-else-if="hasSearched && !searchError">
        <div class="section-head">
          <h2>待取样到货</h2><span class="hint">共 {{ total }} 条</span>
        </div>
        <p v-if="!rows.length" class="notice">{{ appliedKeyword ? '没有匹配的待取样到货。' : '暂无待取样到货。' }}</p>
        <ul v-else class="result-list">
          <li v-for="row in rows" :key="row.id">
            <button class="result-row" type="button" @click="selectArrival(row)">
              <span class="result-title">
                <span class="result-material"><strong>{{ row.material_name }}</strong><span>{{ row.material_code }}</span></span>
                <span class="result-qty" aria-label="到货数量"><strong>{{ row.received_qty }}</strong> 件</span>
              </span>
              <span class="result-fields">
                <span>批次</span><strong>{{ row.lot_no || '未填写' }}</strong>
                <span>采购单</span><span>{{ row.po_number }}</span>
                <span>供应商</span><span>{{ row.supplier_name || row.supplier_code || '—' }}</span>
                <span>到货时间</span><time>{{ row.received_at || '—' }}</time>
              </span>
            </button>
          </li>
        </ul>
        <nav v-if="pageCount > 1" class="pager" aria-label="到货查询分页">
          <button type="button" :disabled="page <= 1" @click="runSearch(page - 1, appliedKeyword)">上一页</button>
          <span>{{ page }} / {{ pageCount }} 页</span>
          <button type="button" :disabled="page >= pageCount" @click="runSearch(page + 1, appliedKeyword)">下一页</button>
        </nav>
      </template>
    </div>

    <template v-else>
      <button type="button" class="back" :disabled="submitting" @click="returnToResults">返回待取样列表</button>
      <section class="batch" aria-labelledby="pda-batch-title">
        <div class="section-head">
          <h2 id="pda-batch-title" ref="batchTitle" tabindex="-1">核对到货</h2>
          <span class="state" :class="{ done: arrival.inspection_id }">{{ arrival.inspection_id ? '已取样' : '待取样' }}</span>
        </div>
        <dl class="batch-fields">
          <div><dt>采购单</dt><dd>{{ arrival.po_number }}</dd></div>
          <div><dt>批次</dt><dd>{{ arrival.lot_no || '未填写' }}</dd></div>
          <div><dt>物料</dt><dd>{{ arrival.material_name }}（{{ arrival.material_code }}）</dd></div>
          <div><dt>供应商</dt><dd>{{ supplier(arrival) }}</dd></div>
          <div><dt>到货数量</dt><dd>{{ quantity ?? arrival.received_qty }} 件</dd></div>
          <div><dt>到货时间</dt><dd>{{ arrival.received_at || '—' }}</dd></div>
          <div v-if="arrival.material_spec"><dt>规格</dt><dd>{{ arrival.material_spec }}</dd></div>
          <div v-if="arrival.project_name"><dt>项目</dt><dd>{{ arrival.project_name }}</dd></div>
        </dl>
      </section>

      <section v-if="arrival.inspection_id" class="notice complete" aria-label="取样结果" role="status">
        <h2>该批次已取样</h2>
        <p>检验单：{{ arrival.inspection_number || `#${arrival.inspection_id}` }}</p>
        <RouterLink v-if="canInspect" class="primary action-link" :to="{ path: '/pda/inspection', query: { inspection: String(arrival.inspection_id) } }">去检验</RouterLink>
      </section>
      <template v-else>
        <p v-if="planLoading" class="notice" role="status">正在核对到货和取样配置…</p>
        <div v-else-if="planError" class="notice" role="alert">
          <p v-if="submitError" class="error">{{ submitError }}</p>
          <p class="error">{{ planError }}</p>
          <button type="button" @click="loadSelection(needsVerification)">重新核对</button>
        </div>
        <p v-else-if="!methods.length" class="notice">没有可用的取样方法。请联系维护人员检查物料或通用的来料检验配置。</p>
        <template v-else>
          <div v-if="submitError" class="notice" role="alert">
            <p class="error">{{ submitError }}</p>
            <button v-if="needsVerification" type="button" @click="loadSelection(true)">核对当前取样状态</button>
          </div>
          <form v-if="!reviewing" class="sampling-form" @submit.prevent="startReview">
            <div class="section-head"><h2>填写实取数量</h2></div>
            <fieldset v-for="method in methods" :key="method.id" class="method">
              <legend>{{ method.name }} <span class="state">{{ required(method) ? '必检' : '非必检' }}</span></legend>
              <ul class="categories">
                <li v-for="(section, index) in method.sections" :key="index">
                  <strong>{{ section.category_name }}</strong>
                  <span class="hint">{{ section.required ? '必检' : '非必检' }}；{{ section.ratio_percent === null ? '无配置比例' : `${section.ratio_percent}%` }}</span>
                  <p>{{ section.item_names.length ? section.item_names.join('、') : '无启用点检项目' }}</p>
                </li>
              </ul>
              <div class="method-qty">
                <p class="suggestion">建议：{{ method.suggested_count === null ? '请手工确认' : `${method.suggested_count} 件` }}</p>
                <label class="quantity-field" :for="`sample-${method.id}`">
                  <span>实取数量（件）</span>
                  <input :id="`sample-${method.id}`" v-model="counts[method.id]" type="text" inputmode="numeric" autocomplete="off"
                    :aria-invalid="Boolean(fieldErrors[method.id])" :aria-describedby="fieldErrors[method.id] ? `sample-error-${method.id}` : undefined"
                    :disabled="submitting || needsVerification" @input="clearFieldError(method.id)" />
                </label>
              </div>
              <p v-if="fieldErrors[method.id]" :id="`sample-error-${method.id}`" class="error" role="alert">{{ fieldErrors[method.id] }}</p>
            </fieldset>
            <button type="submit" class="primary full" :disabled="needsVerification">核对并确认</button>
          </form>

          <section v-else class="notice review" aria-labelledby="pda-review-title" :aria-busy="submitting">
            <h2 id="pda-review-title" ref="reviewTitle" tabindex="-1">确认实取数量</h2>
            <p>采购单 {{ arrival.po_number }}，批次 {{ arrival.lot_no || '未填写' }}。提交后将生成一张检验单，不能对同一到货重复取样。</p>
            <dl class="review-counts">
              <div v-for="method in reviewRows" :key="method.id"><dt>{{ method.name }}</dt><dd>{{ method.count }} 件</dd></div>
            </dl>
            <p><strong>各方法合计 {{ reviewTotal }} 件</strong></p>
            <div class="review-actions">
              <button type="button" :disabled="submitting" @click="returnToEdit">返回修改</button>
              <button type="button" class="primary" :disabled="submitting || needsVerification" @click="submitSampling">{{ submitting ? '提交中…' : '确认取样' }}</button>
            </div>
          </section>
        </template>
      </template>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import { isAxiosError } from 'axios'
import request, { unwrapDetail } from '@/api/request'
import { visiblePdaEntries } from '@/composables/usePdaAccess'
import { useUserStore } from '@/stores/user'

interface Arrival {
  id: number
  po_number: string
  lot_no: string
  project_name: string
  material_name: string
  material_code: string
  material_spec: string
  supplier_name: string
  supplier_code: string
  received_qty: number
  received_at: string
  inspection_id: number | null
  inspection_number: string | null
}
interface Section {
  category_name: string
  required: boolean
  ratio_percent: string | null
  item_names: string[]
}
interface Method { id: number; name: string; suggested_count: number | null; sections: Section[] }
interface Envelope<T> { code: number; data: T }
interface ArrivalPage { records: Arrival[]; total: number; current: number }
interface SamplingPlan { methods: Method[]; received_qty: number; fingerprint?: string }
interface Receipt { id: number; number: string }

const base = '/qc/incoming/arrivals/'
const pageSize = 12
const maxSamples = 2000
const user = useUserStore()
const inspectionMenu = 'qc_iqc_execution.inspection'
const canInspect = computed(() => visiblePdaEntries(user.user, user.menus).some(entry => entry.code === inspectionMenu))
const batchTitle = ref<HTMLElement | null>(null)
const reviewTitle = ref<HTMLElement | null>(null)
const keyword = ref('')
const appliedKeyword = ref('')
const searching = ref(false)
const hasSearched = ref(false)
const searchError = ref('')
const rows = ref<Arrival[]>([])
const page = ref(1)
const total = ref(0)
const pageCount = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
const arrival = ref<Arrival | null>(null)
const quantity = ref<number | null>(null)
const fingerprint = ref<string>()
const methods = ref<Method[]>([])
const counts = ref<Record<number, string>>({})
const fieldErrors = ref<Record<number, string>>({})
const planLoading = ref(false)
const planError = ref('')
const submitError = ref('')
const needsVerification = ref(false)
const reviewing = ref(false)
const submitting = ref(false)
const reviewRows = computed(() => methods.value.map(m => ({ id: m.id, name: m.name, count: Number(counts.value[m.id]) })))
const reviewTotal = computed(() => reviewRows.value.reduce((sum, m) => sum + m.count, 0))
let searchVersion = 0
let selectionVersion = 0
const editedCounts = ref(false)
const hasUnconfirmedCounts = computed(() => Boolean(arrival.value && !arrival.value.inspection_id && (editedCounts.value || reviewing.value)))

function warnUnload(event: BeforeUnloadEvent) {
  if (!hasUnconfirmedCounts.value && !submitting.value) return
  event.preventDefault()
  event.returnValue = ''
}
async function confirmLeave() {
  if (submitting.value) return false
  if (!hasUnconfirmedCounts.value) return true
  return ElMessageBox.confirm('离开将丢失尚未确认的实取数量。', '保留取样填写？', {
    confirmButtonText: '放弃并离开', cancelButtonText: '继续填写', type: 'warning',
    customClass: 'pda-sampling-discard', closeOnClickModal: false,
  }).then(() => true, () => false)
}
onBeforeRouteLeave(confirmLeave)
onMounted(() => { void runSearch(); window.addEventListener('beforeunload', warnUnload) })
onBeforeUnmount(() => { ++searchVersion; ++selectionVersion; window.removeEventListener('beforeunload', warnUnload) })

function supplier(row: Arrival) {
  return [row.supplier_name, row.supplier_code && row.supplier_name ? `（${row.supplier_code}）` : row.supplier_code].filter(Boolean).join('') || '—'
}
function required(method: Method) { return method.sections.some(s => s.required) }
function errorMessage(error: unknown, fallback: string) {
  if (isAxiosError(error)) {
    const body = error.response?.data as { detail?: unknown; msg?: unknown } | undefined
    for (const value of [body?.detail, body?.msg]) {
      if (typeof value === 'string' && value.trim()) return value
      if (Array.isArray(value) && value.every(item => typeof item === 'string')) return value.join('；')
    }
  }
  return fallback
}
function syncRow(updated: Arrival) {
  arrival.value = updated
  rows.value = rows.value.map(row => row.id === updated.id ? updated : row)
}

async function runSearch(targetPage = 1, searchTerm = keyword.value) {
  if (searching.value) return
  const term = searchTerm.trim()
  const version = ++searchVersion
  searching.value = true
  searchError.value = ''
  appliedKeyword.value = term
  try {
    const result = await request.get<never, Envelope<ArrivalPage>>(base, { params: { status: 'UNSAMPLED', search: term || undefined, page: targetPage, pageSize } })
    if (version !== searchVersion) return
    rows.value = result.data.records
    total.value = result.data.total
    page.value = result.data.current
    hasSearched.value = true
  } catch (error) {
    if (version !== searchVersion) return
    rows.value = []
    searchError.value = errorMessage(error, '查询失败，请检查网络后重试。')
  } finally {
    if (version === searchVersion) searching.value = false
  }
}

function clearFilter() {
  keyword.value = ''
  void runSearch()
}

async function selectArrival(row: Arrival) {
  arrival.value = row
  quantity.value = null
  fingerprint.value = undefined
  methods.value = []
  counts.value = {}
  fieldErrors.value = {}
  planError.value = ''
  submitError.value = ''
  needsVerification.value = false
  reviewing.value = false
  editedCounts.value = false
  void nextTick(() => batchTitle.value?.focus())
  await loadSelection(false)
}

async function returnToResults() {
  if (!await confirmLeave()) return
  ++selectionVersion
  arrival.value = null
  planLoading.value = false
  await runSearch(1, appliedKeyword.value)
}

async function loadSelection(preserveCounts: boolean) {
  if (!arrival.value || submitting.value) return
  const id = arrival.value.id
  const version = ++selectionVersion
  planLoading.value = true
  planError.value = ''
  try {
    const response = await request.get<never, Arrival | Envelope<Arrival>>(`${base}${id}/`)
    if (version !== selectionVersion) return
    const updated = unwrapDetail<Arrival>(response)
    if (updated?.id !== id) throw new Error('invalid arrival response')
    syncRow(updated)
    if (updated.inspection_id) {
      submitError.value = ''
      needsVerification.value = false
      return
    }
    const { data } = await request.get<never, Envelope<SamplingPlan>>(`${base}${id}/sampling/`)
    if (version !== selectionVersion) return
    const samePlan = !fingerprint.value || !data.fingerprint || fingerprint.value === data.fingerprint
    fingerprint.value = data.fingerprint
    quantity.value = data.received_qty
    methods.value = data.methods
    counts.value = Object.fromEntries(data.methods.map(method => [method.id,
      (preserveCounts && samePlan ? counts.value[method.id] : undefined) ?? (method.suggested_count === null ? '' : String(method.suggested_count)),
    ]))
    fieldErrors.value = {}
    needsVerification.value = false
    reviewing.value = false
  } catch (error) {
    if (version === selectionVersion) planError.value = errorMessage(error, '无法核对到货或取样配置，请检查网络后重试。')
  } finally {
    if (version === selectionVersion) planLoading.value = false
  }
}

function clearFieldError(id: number) {
  editedCounts.value = true
  delete fieldErrors.value[id]
  submitError.value = ''
}
function startReview() {
  if (!arrival.value || submitting.value || needsVerification.value) return
  const errors: Record<number, string> = {}
  submitError.value = ''
  for (const method of methods.value) {
    const raw = (counts.value[method.id] ?? '').trim()
    const value = Number(raw)
    if (!/^\d+$/.test(raw) || !Number.isSafeInteger(value)) errors[method.id] = '请填写非负整数。'
    else if (value > (quantity.value ?? arrival.value.received_qty)) errors[method.id] = '实取数量不得超过到货数量。'
    else if (!value && required(method)) errors[method.id] = '必检方法至少取 1 件。'
    else if (value && method.sections.some(section => !section.item_names.length)) errors[method.id] = '该方法含未配置点检项目的类别，请联系维护人员补齐。'
  }
  fieldErrors.value = errors
  const firstError = Object.keys(errors)[0]
  if (firstError) { void nextTick(() => document.getElementById(`sample-${firstError}`)?.focus()); return }
  if (reviewTotal.value < 1 || reviewTotal.value > maxSamples) {
    submitError.value = `各方法合计须为 1 至 ${maxSamples} 件。`
    return
  }
  reviewing.value = true
  void nextTick(() => reviewTitle.value?.focus())
}
function returnToEdit() {
  reviewing.value = false
  void nextTick(() => { const first = methods.value[0]; if (first) document.getElementById(`sample-${first.id}`)?.focus() })
}
async function submitSampling() {
  if (!arrival.value || !reviewing.value || submitting.value || needsVerification.value) return
  const selected = arrival.value
  const version = selectionVersion
  submitting.value = true
  submitError.value = ''
  try {
    const { data } = await request.post<never, Envelope<Receipt>>(`${base}${selected.id}/sampling/`, {
      methods: reviewRows.value.map(method => ({ id: method.id, sample_count: method.count })),
      fingerprint: fingerprint.value,
    })
    if (version !== selectionVersion) return
    syncRow({ ...selected, inspection_id: data.id, inspection_number: data.number })
    reviewing.value = false
  } catch (error) {
    if (version !== selectionVersion) return
    submitting.value = false
    reviewing.value = false
    needsVerification.value = true
    submitError.value = errorMessage(error, '未能确认提交结果。请先核对批次状态，不要重复提交。')
    // 处理其他终端抢先取样，也处理服务器已保存但本机响应丢失。
    await loadSelection(true)
  } finally {
    if (version === selectionVersion) submitting.value = false
  }
}
</script>

<style scoped>
.pda-sampling {
  --touch: 48px;
  --inset: 10px;
  --control-radius: 4px;
  min-inline-size: 0;
  max-inline-size: 680px;
  margin-inline: auto;
  color: var(--pda-ink);
  font-size: 14px;
  line-height: 1.4;
}
.page-head {
  padding: 5px var(--inset);
  margin-bottom: 8px;
  border-inline-start: 3px solid var(--pda-blue);
  background: var(--pda-tint);
}
h2, legend { min-inline-size: 0; overflow-wrap: anywhere; }
h2 { margin: 0; font-size: 15px; font-weight: 700; }
p { margin: 6px 0; overflow-wrap: anywhere; }
label { display: block; margin-block-end: 4px; font-weight: 650; }
.scan-form, .batch, .sampling-form, .notice, .search-results.has-results {
  box-sizing: border-box;
  margin: 0 0 8px;
  padding: var(--inset);
  border: 1px solid var(--pda-line);
  background: var(--pda-surface);
}
.scan-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 6px; }
input, button, .action-link {
  box-sizing: border-box;
  min-block-size: var(--touch);
  padding: 6px 10px;
  border: 1px solid var(--pda-line);
  border-radius: var(--control-radius);
  background: var(--pda-surface);
  color: var(--pda-ink);
  font: inherit;
}
input { inline-size: 100%; min-inline-size: 0; font-size: 16px; }
input::placeholder { color: var(--pda-muted); opacity: 1; }
input[aria-invalid='true'] { border-color: var(--pda-danger); background: var(--pda-danger-bg); }
button { cursor: pointer; white-space: nowrap; }
button:active:not(:disabled), .action-link:active { background: var(--pda-tint); }
button:disabled, input:disabled { background: var(--pda-bg); color: var(--pda-muted); cursor: not-allowed; }
button:focus-visible, input:focus-visible, a:focus-visible, h2:focus-visible { outline: 2px solid var(--pda-focus); outline-offset: 2px; }
.primary { background: var(--pda-blue); color: var(--pda-on-blue); border-color: var(--pda-blue); font-weight: 700; }
.primary:active:not(:disabled) { background: var(--pda-blue-pressed); color: var(--pda-on-blue); }
.primary:disabled { border-color: var(--pda-line); }
.action-link { display: inline-flex; align-items: center; text-decoration: none; }
.hint { color: var(--pda-muted); font-size: .875rem; }
.error { padding: 6px 8px; color: var(--pda-danger); background: var(--pda-danger-bg); }
.section-head, .result-title, .pager { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.section-head .hint { flex: none; }
.result-list, .categories { margin: 0; padding: 0; list-style: none; }
.result-list { margin-inline: calc(-1 * var(--inset)); border-block-start: 1px solid var(--pda-line); }
.result-list li + li { border-block-start: 1px solid var(--pda-line); }
.result-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 2px;
  width: 100%;
  min-block-size: 72px;
  padding: 7px var(--inset);
  border: 0;
  border-radius: 0;
  text-align: start;
  white-space: normal;
  overflow-wrap: anywhere;
}
.result-row:focus-visible { outline-offset: -2px; }
.result-title { align-items: start; margin-block-end: 6px; }
.result-material { display: grid; min-inline-size: 0; gap: 2px; }
.result-material strong { font-size: 1rem; }
.result-material > span { color: var(--pda-muted); font-size: .8125rem; }
.result-fields { display: grid; grid-template-columns: 4.25rem minmax(0, 1fr); gap: 3px 8px; font-size: .875rem; }
.result-fields > :nth-child(odd) { color: var(--pda-muted); }
.result-fields time, .result-qty { font-variant-numeric: tabular-nums; }
.result-qty { flex: none; padding: 2px 7px; border-radius: 4px; background: var(--pda-tint); color: var(--pda-blue-pressed); font-size: .875rem; }
.state {
  display: inline-block;
  flex: none;
  padding: 2px 6px;
  border-radius: 2px;
  background: var(--pda-warning-bg);
  color: var(--pda-warning);
  font-size: .75rem;
  white-space: nowrap;
}
.state.done, .complete { background: var(--pda-success-bg); color: var(--pda-success); }
.back { margin: 0 0 6px; padding-inline: var(--inset); color: var(--pda-blue); }
.batch-fields, .review-counts { margin: 6px 0 0; font-variant-numeric: tabular-nums; }
.batch-fields div, .review-counts div {
  display: grid;
  grid-template-columns: 4.5em minmax(0, 1fr);
  gap: 8px;
  padding: 4px 0;
  border-block-start: 1px solid var(--pda-line);
}
.batch-fields dt, .review-counts dt, dd { overflow-wrap: anywhere; }
.batch-fields dt, .review-counts dt { color: var(--pda-muted); }
dd { min-inline-size: 0; margin: 0; }
.review-counts div { grid-template-columns: minmax(0, 1fr) auto; }
.review-counts dd { font-weight: 700; }
.method {
  min-inline-size: 0;
  margin: 8px 0;
  padding: 3px 0 8px;
  border: 0;
  border-block-end: 1px solid var(--pda-line);
}
.method legend { box-sizing: border-box; width: 100%; padding: 5px 6px; background: var(--pda-tint); font-weight: 700; }
.method legend .state { margin-inline-start: 4px; vertical-align: baseline; }
.categories li { border-block-end: 1px solid var(--pda-line); padding: 4px 0; overflow-wrap: anywhere; }
.categories strong { margin-inline-end: 6px; }
.categories p { margin: 2px 0 0; }
.method-qty {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 9em);
  align-items: end;
  gap: 6px;
  margin-block-start: 6px;
}
.quantity-field { min-inline-size: 0; margin: 0; }
.quantity-field span { display: block; margin-block-end: 4px; }
.suggestion { align-self: end; margin: 0; padding: 7px 0; font-weight: 650; }
.full { width: 100%; }
/* 操作紧跟表单底部，不覆盖输入点或软键盘。 */
.review-actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin-top: 8px; }
.pager { margin-top: 6px; font-variant-numeric: tabular-nums; }
:global(.pda-sampling-discard.el-message-box) { width: min(calc(100% - 24px), 420px); }
:global(.pda-sampling-discard .el-button) { min-height: 48px; }
</style>
