import request, { unwrapDetail } from './request'
import { listMaterials, type Material, type PageResult } from './masterdata'
import type { ProcessSamplingQueueRow } from './processSamplingQueue'

export type ManualRegistrationWorkType = 'finished-receipt' | 'shipment' | 'transfer' | 'sales-return' | 'production-return'
export type ProcessWorkType = 'process' | 'last-piece' | ManualRegistrationWorkType

export function processWorkTypeFromMeta(value: unknown): ProcessWorkType {
  if (value === 'last-piece' || isManualRegistrationWorkType(value)) return value
  return 'process'
}

export function isManualRegistrationWorkType(workType: unknown): workType is ManualRegistrationWorkType {
  return workType === 'finished-receipt' || workType === 'shipment' || workType === 'transfer'
    || workType === 'sales-return' || workType === 'production-return'
}

export function manualDocumentLabel(workType: ManualRegistrationWorkType) {
  return {
    'finished-receipt': '单据号', shipment: '发货单号', transfer: '移库单号',
    'sales-return': '退货单号', 'production-return': '退料单号',
  }[workType]
}

export const salesOrderNoLabel = '原销售单号'
export const salesOrderNoMaxLength = 128
export const shopTaskNoLabel = '车间任务号'
export const shopTaskNoMaxLength = 128

export function manualRegistrationSearchPlaceholder(workType: ManualRegistrationWorkType) {
  const document = manualDocumentLabel(workType)
  if (workType === 'sales-return') return `${document} / ${salesOrderNoLabel} / 行号 / 批号 / 产品`
  if (workType === 'production-return') return `${document} / ${shopTaskNoLabel} / 行号 / 批号 / 产品`
  return `${document} / 行号 / 批号 / 产品${workType === 'transfer' ? ' / 库房' : ''}`
}

function executionBase(workType: ProcessWorkType) {
  return `/qc/${workType}`
}

interface Envelope<T> {
  code: number
  msg: string
  data: T
}

export interface ProcessSamplingSource extends ProcessSamplingQueueRow {
  id: number
}

export interface ManualRegistrationInput {
  document_no: string
  line_no: string
  lot_no: string
  material_id: number
  submitted_quantity: string
  unit: string
}

export interface TransferRegistrationInput extends ManualRegistrationInput {
  from_warehouse: string
  to_warehouse: string
}

export interface SalesReturnRegistrationInput extends ManualRegistrationInput {
  sales_order_no: string
}

export interface ProductionReturnRegistrationInput extends ManualRegistrationInput {
  shop_task_no: string
}

interface ManualRegistrationSourceBase extends ManualRegistrationInput {
  id: number
  source_label: string
  product_code: string
  product_name: string
  product_spec: string
  registered_at: string
}

export interface TransferRegistrationSource extends ManualRegistrationSourceBase, TransferRegistrationInput {
  inspection_type: 'TRANSFER'
}

export interface SalesReturnRegistrationSource extends ManualRegistrationSourceBase, SalesReturnRegistrationInput {
  inspection_type: 'SALES_RETURN'
}

export interface ProductionReturnRegistrationSource extends ManualRegistrationSourceBase, ProductionReturnRegistrationInput {
  inspection_type: 'PRODUCTION_RETURN'
}

export type ManualRegistrationSource = TransferRegistrationSource | SalesReturnRegistrationSource | ProductionReturnRegistrationSource | (ManualRegistrationSourceBase & {
  inspection_type: 'FINISHED_RECEIPT' | 'SHIPMENT'
})

export interface ManualRegistrationMaterial {
  id: number
  code: string
  name: string
  spec: string
  unit: string
}

export type ExecutionSamplingSource = ProcessSamplingSource | ManualRegistrationSource

export function isManualRegistrationSource(source: ExecutionSamplingSource): source is ManualRegistrationSource {
  return 'document_no' in source
}

export interface ProcessScope {
  material_id: number | null
  process_step_id: number | null
  inspection_category_id: number
}

export interface ProcessStandardItem {
  id: number
  item_name: string
  value_type: string
  check_method_name: string
  tool: string
  standard: string
  lower_limit: string | null
  upper_limit: string | null
  unit: string
  is_key: boolean
}

export interface ProcessStandardPreview {
  scope: ProcessScope
  items: ProcessStandardItem[]
  fingerprint: string
}

export interface ManualRegistrationTakeInput {
  scope: ProcessScope
  fingerprint: string
  sample_count: number
}

export interface ProcessTakeInput extends ManualRegistrationTakeInput {
  submitted_quantity: string
  unit: string
}

export type ProcessPointResult = 'OK' | 'NG'

export interface ProcessInspectionSample {
  number: number
  revision: number
  judgement: ProcessPointResult | ''
  results: Record<string, { value: string; result: ProcessPointResult | '' }>
}

export interface ProcessInspectionRow {
  id: number
  source: ExecutionSamplingSource
  status: 'OPEN' | 'COMPLETED'
  judgement: ProcessPointResult | ''
  submitted_quantity: string
  unit: string
  sample_count: number
  created_at: string
  completed_at: string | null
}

export interface ProcessInspection extends ProcessInspectionRow {
  standard_snapshot: ProcessStandardPreview
  samples: ProcessInspectionSample[]
}

interface Query {
  search: string
  page: number
  pageSize: number
}

interface LocalDefinition {
  id: number
  code: string
  name: string
}

type DefinitionList = { records: LocalDefinition[]; total?: number } | LocalDefinition[]

export function listPendingProcessSampling(workType: ProcessWorkType, params: Query) {
  return request.get<unknown, Envelope<Pick<PageResult<ExecutionSamplingSource>, 'records' | 'total'>>>(
    `${executionBase(workType)}/sampling/`, { params },
  )
}

function registrationsBase(workType: ManualRegistrationWorkType) {
  return `${executionBase(workType)}/registrations`
}

export function listManualRegistrations(workType: ManualRegistrationWorkType, params: Query) {
  return request.get<unknown, Envelope<PageResult<ManualRegistrationSource>>>(`${registrationsBase(workType)}/`, { params })
}

export function listManualRegistrationMaterials(workType: ManualRegistrationWorkType, params: Query) {
  return request.get<unknown, Envelope<PageResult<ManualRegistrationMaterial>>>(`${registrationsBase(workType)}/materials/`, { params })
}

export function createManualRegistration(workType: 'transfer', input: TransferRegistrationInput): Promise<TransferRegistrationSource>
export function createManualRegistration(workType: 'sales-return', input: SalesReturnRegistrationInput): Promise<SalesReturnRegistrationSource>
export function createManualRegistration(workType: 'production-return', input: ProductionReturnRegistrationInput): Promise<ProductionReturnRegistrationSource>
export function createManualRegistration(workType: Exclude<ManualRegistrationWorkType, 'transfer' | 'sales-return' | 'production-return'>, input: ManualRegistrationInput): Promise<ManualRegistrationSource>
export async function createManualRegistration(workType: ManualRegistrationWorkType, input: ManualRegistrationInput | TransferRegistrationInput | SalesReturnRegistrationInput | ProductionReturnRegistrationInput) {
  const response = await request.post<unknown, Envelope<ManualRegistrationSource>>(`${registrationsBase(workType)}/`, input)
  return unwrapDetail<ManualRegistrationSource>(response)
}

export function isValidSubmittedQuantity(amount: string) {
  return /^\d{1,12}(?:\.\d{1,6})?$/.test(amount) && Number(amount) > 0
}

export async function listLocalProcessDefinitions(workType: ProcessWorkType, kind: 'processes' | 'categories') {
  // 工序为公共定义；检验类别由各自的执行接口提供。
  const url = kind === 'processes' ? '/qc/config/processes/' : `${executionBase(workType)}/categories/`
  const options: LocalDefinition[] = []
  for (let page = 1; ; page++) {
    const response = await request.get<unknown, Envelope<DefinitionList> | LocalDefinition[]>(url, {
      params: { is_active: true, ordering: 'code', page, pageSize: 200 },
    })
    const data = unwrapDetail<DefinitionList>(response)
    if (Array.isArray(data)) return data
    options.push(...data.records)
    if (!data.records.length || data.total === undefined || options.length >= data.total) return options
  }
}

export async function resolveProcessMaterial(productCode: string): Promise<(Material & { id: number }) | null> {
  if (!productCode) return null
  // DRF 的现有 search 不是精确匹配，逐页核对 QMS 既有编码；不以名称或近似编码代替。
  for (let page = 1; ; page++) {
    const { data } = await listMaterials({ status: 'ENABLED', search: productCode, ordering: 'id', page, pageSize: 200 })
    const exact = data.records.find((item): item is Material & { id: number } => item.code === productCode && typeof item.id === 'number')
    if (exact) return exact
    if (!data.records.length || data.current * data.pageSize >= data.total) return null
  }
}

export async function previewProcessStandard(workType: ProcessWorkType, id: number, scope: ProcessScope) {
  const response = await request.post<unknown, Envelope<ProcessStandardPreview> | ProcessStandardPreview>(
    `${executionBase(workType)}/sampling/${id}/standard-preview/`, { scope },
  )
  return unwrapDetail<ProcessStandardPreview>(response)
}

async function submitSampling(workType: ProcessWorkType, id: number, input: ManualRegistrationTakeInput) {
  const response = await request.post<unknown, Envelope<{ id: number }> | { id: number }>(
    `${executionBase(workType)}/sampling/${id}/take/`, input,
  )
  return unwrapDetail<{ id: number }>(response)
}

export function takeProcessSample(workType: Exclude<ProcessWorkType, ManualRegistrationWorkType>, id: number, input: ProcessTakeInput) {
  return submitSampling(workType, id, input)
}

export function takeManualRegistrationSample(workType: ManualRegistrationWorkType, id: number, { scope, fingerprint, sample_count }: ManualRegistrationTakeInput) {
  return submitSampling(workType, id, { scope, fingerprint, sample_count })
}

export function listProcessInspections(workType: ProcessWorkType, params: Query & { status?: ProcessInspectionRow['status'] }) {
  return request.get<unknown, Envelope<PageResult<ProcessInspectionRow>>>(`${executionBase(workType)}/inspections/`, { params })
}

export async function getProcessInspection(workType: ProcessWorkType, id: number) {
  const response = await request.get<unknown, Envelope<ProcessInspection> | ProcessInspection>(`${executionBase(workType)}/inspections/${id}/`)
  return unwrapDetail<ProcessInspection>(response)
}

export async function recordProcessSample(
  workType: ProcessWorkType, id: number, sampleNumber: number, revision: number,
  results: Record<string, { value: string; result: ProcessPointResult }>, reason: string,
) {
  const response = await request.post<unknown, Envelope<ProcessInspection> | ProcessInspection>(
    `${executionBase(workType)}/inspections/${id}/record/`, { sample_number: sampleNumber, revision, results, reason },
  )
  return unwrapDetail<ProcessInspection>(response)
}

export async function completeProcessInspection(workType: ProcessWorkType, id: number) {
  const response = await request.post<unknown, Envelope<ProcessInspection> | ProcessInspection>(`${executionBase(workType)}/inspections/${id}/complete/`)
  return unwrapDetail<ProcessInspection>(response)
}

function processErrorData(error: unknown) {
  return (error as { response?: { data?: Record<string, unknown> } } | null)?.response?.data
}

export function processExecutionErrorCode(error: unknown) {
  return processErrorData(error)?.reason_code
}

export function processExecutionError(error: unknown, fallback: string): string {
  const data = processErrorData(error)
  const messages = (value: unknown): string[] => {
    if (typeof value === 'string') return value.trim() ? [value] : []
    if (value && typeof value === 'object') return Object.values(value).flatMap(messages)
    return []
  }
  if (!data || typeof data !== 'object') return fallback
  return (messages(data.detail).join('；') || messages(data.msg).join('；')
    || Object.entries(data).filter(([key]) => key !== 'reason_code').flatMap(([, value]) => messages(value)).join('；')) || fallback
}
