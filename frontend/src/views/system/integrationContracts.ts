/**
 * 接口契约共享层：标准入站的目录、请求字段与返回示例。
 * 接口配置页只读展示，接口调试页负责在线发送；两份数据集中在
 * /api/v1/integration/inbound/master-data/manifest/ 与本地常量，避免两处各写一遍。
 */
import { computed, ref } from 'vue'
import { fetchInboundAuth, fetchReceiverSwitch, fetchMasterManifest, fetchMasterConfig } from '@/api/integrationPlatform'
import type { InboundAuthConfig, ReceiverSwitch, MasterContract, MasterKey, MasterField } from '@/api/integrationPlatform'
import { isAxiosError } from 'axios'

export type CatalogKey = 'auth' | 'arrival'
export interface CatalogEntry { key?: CatalogKey; master?: MasterKey; group: string; name: string; destination: string; state: string; path: string }

export const AUTH_PATH = 'POST /api/v1/integration/inbound/token/'
export const ARRIVAL_PATH = 'POST /api/v1/integration/mes/purchase-arrivals/'

export const authFields = [
  { field: 'account', type: '字符串', required: '是', description: '在「鉴权配置」中设置的统一接口账号，不是系统登录账号。' },
  { field: 'password', type: '字符串', required: '是', description: '该接口账号对应的密码。使用配置时设置的原值。' },
]
export const authRequestExample = `${AUTH_PATH}\nContent-Type: application/json\n\n${JSON.stringify({ account: 'mes-inbound-demo', password: '<替换为接口密码>' }, null, 2)}`
export const arrivalFields = [
  ['external_id', '是', '到货明细稳定唯一 ID，最多 128 字符'], ['po_number', '是', '采购单号，最多 64 字符'],
  ['material_code', '是', '产品主档 productCode，字符串，保留前导零'], ['supplier_code', '是', '供应商主档 supplierCode，字符串，保留前导零'],
  ['received_qty', '是', '大于零的整数'], ['received_at', '是', 'ISO 8601，带时区'], ['lot_no', '否', '实际到货批次，最多 64 字符'],
  ['project_name', '否', '项目名称，最多 128 字符'], ['expected_date', '否', 'YYYY-MM-DD 或 null'],
]
export const arrivalExternalId = 'ARR-DEMO-001-01'
export const arrivalRequest = { external_id: arrivalExternalId, po_number: 'PO-DEMO-001', material_code: '000123', supplier_code: 'VEN-000456', received_qty: 200, received_at: '2026-12-08T18:44:27+08:00', lot_no: 'LOT-001' }
export const arrivalResponse = (created: boolean) => ({ code: 0, data: { id: 123, external_id: arrivalExternalId, source_system: 'mes', created } })
export const json = (value: unknown) => JSON.stringify(value ?? null, null, 2)

export function flattenFields(entries: MasterField[], prefix = ''): MasterField[] {
  return entries.flatMap(field => [{ ...field, name: prefix + field.name }, ...flattenFields(field.fields ?? [], prefix + field.name + '.')])
}
/** 字段说明：标签 + 约束 + 可选值，逐段去重去尾标点，避免出现「。；」这类重复标点。 */
export function fieldSummary(field: MasterField) {
  const raw: (string | undefined)[] = [
    field.label, field.help !== field.label ? field.help : undefined, field.nullable ? '可传 null' : undefined,
    field.max_length !== undefined ? `最多 ${field.max_length} 字符` : undefined,
    field.min_length !== undefined ? `至少 ${field.min_length} 字符` : undefined,
    field.choices?.length ? `可选值：${field.choices.map(c => `${c.value}（${c.label}）`).join('、')}` : undefined,
  ]
  const parts = raw.filter((part): part is string => Boolean(part))
    .map(part => part.replace(/[；;。\s]+$/, '').trim()).filter(Boolean)
  return [...new Set(parts)].join('；')
}

/** 接口目录 + 各接口开关状态；接口配置与接口调试两页共用一份取数逻辑。 */
export function useInboundCatalog() {
  const authConfig = ref<InboundAuthConfig>()
  const receiverConfig = ref<ReceiverSwitch>()
  const masterContracts = ref<Partial<Record<MasterKey, MasterContract>>>({})
  const masters = ref<(Record<MasterKey, ReceiverSwitch> & { can_manage: boolean })>()
  const loading = ref(false)
  const authFailed = ref(false), receiverFailed = ref(false), masterFailed = ref(false)

  const groups: CatalogEntry[] = [
    { key: 'auth', group: '公共鉴权', name: '统一鉴权', destination: '标准入站令牌签发', state: '', path: AUTH_PATH },
    ...(['product', 'supplier', 'personnel', 'process'] as const).map((master, index) => ({
      master, group: '基础数据', name: `${['产品信息', '供应商', '人员', '工序'][index]}定义`,
      destination: `${['产品信息', '供应商', '人员', '工序'][index]}定义`, state: '', path: '',
    })),
    { key: 'arrival', group: '检验管理', name: '采购到货明细', destination: '来料取样', state: '', path: ARRIVAL_PATH },
    ...['过程', '末件'].map(name => ({ group: '检验管理', name: `${name}检待检明细`, destination: `${name}检待取样`, state: '快照已用，推送待接入', path: '' })),
    ...['完工', '发货', '移库', '销售退货', '生产退料'].map(name => ({ group: '检验管理', name: `${name}送检单据`, destination: `${name}检待取样`, state: '手工登记，接口待接入', path: '' })),
    { group: '检验管理', name: '超领退料送检单据', destination: '超领退料检', state: '作业未启用', path: '' },
  ]

  function masterContractFor(row: CatalogEntry) { return row.master ? masterContracts.value[row.master] : undefined }
  function entryPath(row: CatalogEntry) { const m = masterContractFor(row); return m ? `${m.method} ${m.path}` : row.path }
  function switchState(row: CatalogEntry) {
    return row.key === 'auth' ? authConfig.value?.enabled : row.key === 'arrival' ? receiverConfig.value?.enabled
      : row.master ? masters.value?.[row.master]?.enabled : undefined
  }
  function canToggle(row: CatalogEntry) {
    return row.key === 'auth' ? !!authConfig.value : row.key === 'arrival' ? !!receiverConfig.value
      : !!(row.master && masters.value?.can_manage)
  }
  function isEffective(row: CatalogEntry) { return !!(authConfig.value?.enabled && switchState(row)) }
  function catalogStatus(row: CatalogEntry) {
    if (!row.key && !row.master) return row.state
    if (loading.value) return '读取中'
    const enabled = switchState(row)
    if (enabled === undefined) {
      const failed = row.key === 'auth' ? authFailed.value : row.key === 'arrival' ? receiverFailed.value : masterFailed.value
      return failed ? '状态读取失败' : '状态不可见'
    }
    if (row.key === 'auth') return enabled ? '鉴权已启用' : '鉴权未启用'
    if (!enabled) return '未启用接收'
    return authConfig.value?.enabled ? '已启用接收' : authConfig.value ? '已开启，统一鉴权关闭' : '已开启，鉴权状态未知'
  }
  function isEnabled(row: CatalogEntry) {
    const state = switchState(row)
    return state === undefined ? row.state === '' : state
  }

  async function load() {
    if (loading.value) return
    loading.value = true
    try {
      const [auth, receiver, manifest, master] = await Promise.allSettled([
        fetchInboundAuth(), fetchReceiverSwitch(), fetchMasterManifest(), fetchMasterConfig(),
      ])
      authConfig.value = auth.status === 'fulfilled' ? auth.value : undefined
      receiverConfig.value = receiver.status === 'fulfilled' ? receiver.value : undefined
      masterContracts.value = manifest.status === 'fulfilled' ? Object.fromEntries(manifest.value.data.interfaces.map(x => [x.key, x])) : {}
      masters.value = master.status === 'fulfilled' ? master.value.data : undefined
      const failed = (r: PromiseSettledResult<unknown>) => r.status === 'rejected' && (!isAxiosError(r.reason) || r.reason.response?.status !== 403)
      authFailed.value = failed(auth); receiverFailed.value = failed(receiver); masterFailed.value = failed(manifest) || failed(master)
    } finally { loading.value = false }
  }

  const enabledContracts = computed(() => groups.filter(row => (row.key || row.master) && isEnabled(row)))

  return {
    authConfig, receiverConfig, masters, masterContracts, groups, loading,
    authFailed, receiverFailed, masterFailed, load,
    masterContractFor, entryPath, switchState, canToggle, isEffective, catalogStatus, isEnabled, enabledContracts,
  }
}