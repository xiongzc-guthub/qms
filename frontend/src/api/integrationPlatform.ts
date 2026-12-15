import request from './request'

export type Choice = { value: string; label: string }
export interface IntegrationOptions { event_types: Choice[]; source_fields: Choice[] }
export interface DispatchConfig {
  id: number
  target_system: string
  target_url: string
  event_type: string
  field_mapping: Record<string, string>
  is_active: boolean
}
export interface DispatchLog {
  id: number
  direction: string
  event_type: string
  source_no: string
  system: string
  status: string
  created_at: string
  payload: unknown
  receipt: unknown
  error: string
}
export interface Envelope<T> { code: number; msg: string; data: T }
export interface Pagination<T> { records: T[]; total: number; current: number; pageSize: number }
const root = '/integration/'
export interface ReceiverSwitch { enabled: boolean }
export interface InboundAuthConfig extends ReceiverSwitch { account: string; has_password: boolean }
export interface InboundAuthUpdate extends ReceiverSwitch { account: string; password?: string }
const inboundAuth = root + 'inbound/auth-config/'
const receiver = root + 'mes/purchase-arrival-config/'
export const fetchInboundAuth = () => request.get<unknown, InboundAuthConfig>(inboundAuth)
export const saveInboundAuth = (data: InboundAuthUpdate) => request.put<unknown, InboundAuthConfig>(inboundAuth, data)
export type MasterKey = 'product' | 'supplier' | 'personnel' | 'process'
export interface MasterField {
  name: string; label: string; type: string; required: boolean; nullable?: boolean; help?: string
  choices?: { value: string | number | boolean; label: string }[]; fields?: MasterField[]; max_length?: number; min_length?: number; min_value?: number; max_value?: number; max_digits?: number; decimal_places?: number
}
export interface MasterExample { status: number; label: string; body: unknown }
export interface MasterContract {
  key: MasterKey; label: string; method: string; path: string; description?: string; fields: MasterField[]; request_example: unknown
  response_examples: MasterExample[]; error_examples: MasterExample[]
}
const masters = root + 'inbound/master-data/'
export const fetchMasterManifest = () => request.get<unknown, Envelope<{ version: number; interfaces: MasterContract[] }>>(masters + 'manifest/')
export const fetchMasterConfig = () => request.get<unknown, Envelope<Record<MasterKey, ReceiverSwitch> & { can_manage: boolean }>>(masters + 'config/')
export const saveMasterSwitch = (key: MasterKey, data: ReceiverSwitch) => request.patch<unknown, Envelope<ReceiverSwitch>>(masters + `config/${key}/`, data)

/** 接口参数字典：哪些参数参与对接、对外参数名叫什么。 */
export interface FieldOption {
  field: string; label: string; required: boolean; enabled: boolean; external_name: string
}
export interface FieldConfigResult { interface: string; fields: FieldOption[] }
export const fetchFieldConfig = (key: MasterKey) =>
  request.get<unknown, Envelope<{ interfaces: { interface: string; fields: FieldOption[] }[] }>>(masters + `field-config/${key}/`)
export const saveFieldConfig = (key: MasterKey, fields: { field: string; enabled: boolean; external_name: string }[]) =>
  request.put<unknown, Envelope<FieldConfigResult>>(masters + `field-config/${key}/`, { fields })
export const resetFieldConfig = (key: MasterKey) =>
  request.delete<unknown, Envelope<FieldConfigResult>>(masters + `field-config/${key}/`)
export const fetchReceiverSwitch = () => request.get<unknown, ReceiverSwitch>(receiver)
export const saveReceiverSwitch = (data: ReceiverSwitch) => request.put<unknown, ReceiverSwitch>(receiver, data)
export const listDispatch = (params: object) => request.get<unknown, Envelope<Pagination<DispatchConfig>>>(root + 'outbound-configs/', { params })
export const fetchIntegrationOptions = () => request.get<unknown, Envelope<IntegrationOptions>>(root + 'outbound-options/')
export const listDispatchLog = (params: object) => request.get<unknown, Envelope<Pagination<DispatchLog>>>(root + 'monitor/', { params })
export function saveDispatch(id: number | undefined, data: Omit<DispatchConfig, 'id'>) {
  return id === undefined ? request.post<unknown, Envelope<DispatchConfig>>(root + 'outbound-configs/', data)
    : request.patch<unknown, Envelope<DispatchConfig>>(root + `outbound-configs/${id}/`, data)
}

/** 接口监控：每个已配置接口一行（成功/失败统计与最近结果）。 */
export interface InterfaceRow {
  key: string
  group: string
  name: string
  direction: 'INBOUND' | 'OUTBOUND'
  method: string
  path: string
  enabled: boolean
  success_count: number
  failure_count: number
  last_status: 'SUCCESS' | 'FAILED' | ''
  last_at: string | null
  last_error: string
}
/** 单个接口的一条执行明细：结果、失败原因与传递字段。 */
export interface InterfaceExecution {
  id: number
  status: 'SUCCESS' | 'FAILED'
  error: string
  source_ref: string
  occurred_at: string
  fields: Record<string, string | number | boolean | null>
  /** 该记录写入时是否保留过字段快照；false 表示升级前的历史记录，只存了摘要。 */
  fields_recorded: boolean
}
export const listInterfaces = (params: object) => request.get<unknown, Envelope<Pagination<InterfaceRow>>>(root + 'interfaces/', { params })
export const listInterfaceExecutions = (key: string, params: object) =>
  request.get<unknown, Envelope<Pagination<InterfaceExecution>>>(root + `interfaces/${encodeURIComponent(key)}/executions/`, { params })
