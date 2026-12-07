/** 质检方案相关接口 */
import request from './request'

export interface PlanCategory {
  id: number
  name: string
  code: string
  sort: number
  is_active: boolean
  plan_count?: number
}

export interface PlanMethod {
  id?: number
  method: string
  method_label?: string
  standard: string
  standard_label?: string
  need_inspector: boolean
  remark: string
  sort?: number
}

export interface QcItem {
  id?: number
  item_library?: number | null
  item_library_code?: string
  name: string
  standard: string
  tool: string
  methods: string[]
  remark: string
  sort?: number
}

export interface QcPlan {
  id?: number
  plan_no: string
  name: string
  category: number | null
  category_name?: string
  status: string
  status_label?: string
  need_serial: boolean
  default_unit: string
  guide_file?: string
  guide_file_url?: string
  trigger_config: Record<string, boolean>
  trigger_labels?: Record<string, boolean>
  remark: string
  item_count?: number
  method_names?: string[]
  created_by_name?: string
  created_at?: string
  updated_at?: string
  /** 表单里始终是数组，避免模板里出现 undefined 判断 */
  methods: PlanMethod[]
  items: QcItem[]
}

export interface PageResult<T> {
  records: T[]
  total: number
  current: number
  pageSize: number
}

export const METHOD_OPTIONS = [
  { value: 'FIRST', label: '首检（自检）' },
  { value: 'PROCESS', label: '过程检' },
  { value: 'PATROL', label: '巡检' },
  { value: 'FINAL', label: '末检' },
  { value: 'IN', label: '入库检' },
  { value: 'OUT', label: '出库检' },
]

export const STANDARD_OPTIONS = [
  { value: 'FULL', label: '全检' },
  { value: 'SAMPLE', label: '抽检' },
]

export const STATUS_OPTIONS = [
  { value: 'DRAFT', label: '草稿' },
  { value: 'ENABLED', label: '启用' },
  { value: 'DISABLED', label: '停用' },
]

export function listPlans(params: Record<string, unknown>) {
  return request.get<unknown, { code: number; data: PageResult<QcPlan> }>('/qc/plans/', { params })
}

export function getPlan(id: number) {
  return request.get<unknown, { code: number; data: QcPlan }>(`/qc/plans/${id}/`)
}

export function createPlan(data: Partial<QcPlan>) {
  return request.post<unknown, { code: number; data: QcPlan }>('/qc/plans/', data)
}

export function updatePlan(id: number, data: Partial<QcPlan>) {
  return request.put<unknown, { code: number; data: QcPlan }>(`/qc/plans/${id}/`, data)
}

export function deletePlan(id: number) {
  return request.delete(`/qc/plans/${id}/`)
}

export function togglePlanStatus(id: number) {
  return request.post<unknown, { code: number; data: { status: string } }>(`/qc/plans/${id}/toggle-status/`)
}

export function getTriggerTemplate() {
  return request.get<unknown, { code: number; data: { config: Record<string, boolean>; labels: Record<string, string> } }>(
    '/qc/plans/trigger-template/',
  )
}

export function listCategories() {
  return request.get<unknown, { code: number; data: PageResult<PlanCategory> }>('/qc/plan-categories/', {
    params: { pageSize: 200 },
  })
}