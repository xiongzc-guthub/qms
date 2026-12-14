import { isAxiosError } from 'axios'
import request from './request'

export type ScrapStatus = 'PENDING' | 'REVIEW' | 'COMPLETED'
export type ScrapAction = 'confirm' | 'transfer' | 'reject'

interface SimulationReceipt {
  receipt_no: string
  mode: 'SIMULATION'
  state: 'MOCK_RECORDED'
  recorded_at: string
}

interface ScrapAudit {
  action: 'CONFIRM' | 'TRANSFER' | 'REJECT'
  from_status: ScrapStatus
  to_status: ScrapStatus
  reason: string
  confirmed_quantity: string | null
  operator: string
  created_at: string
}

export interface ScrapConfirmationRow {
  id: number
  scrap_no: string
  task_card_no: string
  work_order_no: string
  product_code: string
  product_name: string
  product_spec: string
  drawing_no: string
  process_name: string
  scrap_type: string
  declared_quantity: string
  declared_reason: string
  applicant: string
  declared_at: string
  unit: string
  status: ScrapStatus
  decision: '' | 'CONFIRMED' | 'REJECTED'
  confirmed_quantity: string | null
  decision_reason: string
  completed_at: string | null
  updated_at: string
  simulation_receipt: SimulationReceipt | null
}

export interface ScrapConfirmationDetail extends ScrapConfirmationRow {
  audit_history: ScrapAudit[]
}

interface ListQuery {
  status: ScrapStatus
  task_card?: string
  page: number
  pageSize: number
}

interface ScrapPage {
  records: ScrapConfirmationRow[]
  total: number
  current: number
  pageSize: number
}

export type ScrapCommand =
  | { action: 'confirm'; reason: string; confirmed_quantity: string; expected_status: 'PENDING' | 'REVIEW' }
  | { action: 'transfer' | 'reject'; reason: string }

interface ApiResult<T> {
  code: number
  msg: string
  data: T
}

const endpoint = '/qc-scrap/confirmations/'

export async function listScrapConfirmations(params: ListQuery) {
  return (await request.get<unknown, ApiResult<ScrapPage>>(endpoint, { params })).data
}

export async function getScrapConfirmation(id: number) {
  return (await request.get<unknown, ApiResult<ScrapConfirmationDetail>>(`${endpoint}${id}/`)).data
}

export async function submitScrapAction(id: number, { action, ...payload }: ScrapCommand) {
  return (await request.post<unknown, ApiResult<ScrapConfirmationDetail>>(`${endpoint}${id}/${action}/`, payload)).data
}

function errorLines(value: unknown): string[] {
  if (typeof value === 'string') return value.trim() ? [value] : []
  return Array.isArray(value) ? value.flatMap(errorLines) : []
}

export function scrapError(error: unknown, fallback: string) {
  if (!isAxiosError(error)) return fallback
  const payload = error.response?.data
  if (!payload || typeof payload !== 'object') return fallback
  const messages = errorLines(payload.detail ?? payload.msg)
  if (messages.length) return messages.join('；')
  const fields = ['confirmed_quantity', 'reason', 'expected_status', 'task_card', 'non_field_errors']
  const validation = fields.flatMap((field) => errorLines(payload[field]))
  return validation.length ? validation.join('；') : fallback
}
