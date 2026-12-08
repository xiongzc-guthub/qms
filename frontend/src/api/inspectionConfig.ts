import request from './request'

export interface ConfigField {
  key: string
  label: string
  kind: 'text' | 'textarea' | 'number' | 'decimal' | 'switch' | 'select' | 'lookup'
  required?: boolean
  default?: string | number | boolean | null
  options?: { value: string; label: string }[]
  endpoint?: string
  displayKey?: string
  optionLabel?: string
  optionCode?: string
  filter?: Record<string, string>
  readOnly?: boolean
  derivedFrom?: { field: string; key: string }
  matchFields?: { source: string; keys: string[] }
  scopeFiltered?: boolean
  help?: string
  step?: number
  min?: number
  max?: number
}

export interface ConfigDefinition {
  section: string
  resource: string
  title: string
  endpoint: string
  description: string
  fields: ConfigField[]
  materialScoped?: boolean
  commonScope?: boolean
}

export const inspectionSections = [
  { section: 'definitions', code: 'qc_definitions', name: '检验基础定义' },
  { section: 'iqc', code: 'qc_iqc_config', name: '来料检验（IQC）' },
  { section: 'pqc', code: 'qc_pqc_config', name: '过程检验（PQC）' },
]

export const inspectionConfigPath = (section: string, resource: string) => `/qc/configuration/${section}/${resource}`

export async function suggestInspectionCode({ section, resource }: Pick<ConfigDefinition, 'section' | 'resource'>) {
  const response = await request.get<unknown, { code: number; data?: { code?: string } }>('/business-codes/next/', {
    params: { kind: `${section}.${resource}` },
  })
  const code = response?.data?.code
  if (response?.code !== 0 || typeof code !== 'string' || !code.trim()) throw new Error('未取得建议编码')
  return code
}

const cfg = '/qc/config/'
const iqc = '/qc/iqc/'
const pqc = '/qc/pqc/'
const remark: ConfigField = { key: 'remark', label: '备注', kind: 'textarea', default: '' }
const active: ConfigField = { key: 'is_active', label: '启用', kind: 'switch', default: true }
const text = (key: string, label: string, required = false, help?: string): ConfigField =>
  ({ key, label, kind: 'text', required, default: '', help })
const lookup = (key: string, label: string, endpoint: string, params: Partial<ConfigField> = {}): ConfigField =>
  ({ key, label, kind: 'lookup', required: true, endpoint, displayKey: `${key}_name`, optionLabel: 'name',
    optionCode: 'code', filter: { is_active: 'true' }, ...params })
const material = (required: boolean) => lookup('material', '物料', '/md/materials/', {
  required, filter: { status: 'ENABLED' }, help: required ? '在基础数据中维护后选择。' : '留空表示通用。',
})
const category = (key: string) => lookup(key, '检验类别', cfg + 'categories/')
const checkMethod = lookup('check_method', '检查方法', cfg + 'check-methods/')
const processStep = lookup('process_step', '工序', cfg + 'processes/')
const pointFields: ConfigField[] = [
  text('item_name', '点检项目名称', true),
  { key: 'value_type', label: '判定方式', kind: 'select', required: true, default: 'TEXT', options: [
    { value: 'NUMERIC', label: '数值' }, { value: 'TEXT', label: '文本' }, { value: 'SELECT', label: '选项' },
  ] },
  text('tool', '检测工具'),
  { ...text('standard', '判定标准', true), kind: 'textarea' },
  { key: 'lower_limit', label: '下限', kind: 'decimal', default: null, help: '数值型可填，最多六位小数。' },
  { key: 'upper_limit', label: '上限', kind: 'decimal', default: null, help: '数值型可填，不能低于下限。' },
  text('unit', '单位'),
  { key: 'is_key', label: '关键项', kind: 'switch', default: false },
]
const make = (section: string, resource: string, title: string, description: string, fields: ConfigField[],
  opts: Pick<ConfigDefinition, 'materialScoped' | 'commonScope'> = {}): ConfigDefinition => ({ section, resource, title, description,
  endpoint: ({ definitions: cfg, iqc, pqc } as Record<string, string>)[section] + resource + '/',
  fields: [text('code', '编码'), ...fields, active], ...opts })
const simple = (resource: string, name: string, description: string) =>
  make('definitions', resource, name + '定义', description, [text('name', name + '名称', true), remark])

export const configDefinitions: ConfigDefinition[] = [
  make('definitions', 'categories', '检验类别定义', '', [
    text('name', '检验类别名称', true),
    { key: 'work_type', label: '所属检验作业', kind: 'select', default: '', options: [
      { value: 'INCOMING', label: '来料检' }, { value: 'PROCESS', label: '过程检验' },
      { value: 'FINISHED_RECEIPT', label: '完工检验' }, { value: 'LAST_PIECE', label: '末件检验' },
      { value: 'SHIPMENT', label: '发货检' }, { value: 'TRANSFER', label: '移库检' },
      { value: 'SALES_RETURN', label: '销售退货检' }, { value: 'PRODUCTION_RETURN', label: '生产退料检' },
      { value: 'EXCESS_RETURN', label: '超领退料检' },
    ] }, remark,
  ]),
  simple('check-methods', '检查方法', '统一维护目视、尺寸检查等检查方法。'),
  simple('scrap-attributes', '报废属性', '先维护属性，再在报废类型中选用。'),
  make('definitions', 'scrap-types', '报废类型定义', '定义报废类型及对应属性。', [
    text('name', '报废类型名称', true),
    lookup('scrap_attribute', '报废属性', cfg + 'scrap-attributes/'), remark,
  ]),
  simple('processes', '工序', '独立运行时本地维护，后续可通过 MES 对接。'),
  make('definitions', 'process-scrap-rules', '工序报废关联定义', '指定工序可使用的报废类型；属性由报废类型带出。', [
    lookup('process', '工序', cfg + 'processes/'), lookup('scrap_type', '报废类型', cfg + 'scrap-types/'),
    { ...text('scrap_attribute_name', '报废属性'), readOnly: true, derivedFrom: { field: 'scrap_type', key: 'scrap_attribute_name' } }, remark,
  ]),
  make('iqc', 'contents', '来料检验内容定义', '为物料指定类别、检查方法和检验项目。', [
    material(true), category('category'), checkMethod, ...pointFields,
  ], { materialScoped: true }),
  make('iqc', 'sampling-ratios', '来料抽检比例定义', '为检验类别维护通用或特定物料的抽检比例配置；不根据 AQL 自动计算。', [
    material(false), lookup('category', '检验类别', cfg + 'categories/', { filter: { is_active: 'true', scope: 'iqc' } }),
    { key: 'ratio_percent', label: '抽检比例（%）', kind: 'number', required: true, step: 0.01, min: 0.01, max: 100 },
    text('aql_mark', 'AQL 标记', false, '仅记录标记，不代表自动执行 AQL 抽样。'),
  ], { materialScoped: true, commonScope: true }),
  make('iqc', 'material-attributes', '原材料检验属性定义', '对物料维护需要记录或关注的检验属性。', [material(true), text('name', '检验属性名称', true), remark], { materialScoped: true }),
  make('pqc', 'contents', '过程检验内容定义', '按产品、工序和类别直接录入点检项目及判定标准。', [
    material(false), processStep, category('inspection_category'), checkMethod, ...pointFields,
    { key: 'sort_order', label: '排序', kind: 'number', default: 0, min: 0, step: 1 }, remark,
  ], { materialScoped: true, commonScope: true }),
]
