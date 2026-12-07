/** 缺陷原因库接口。路由最终前缀 /api/v1/qc/defect/，由主控在 config/urls.py 挂载。 */
import request from './request'

export interface DefectCategory {
  id: number
  name: string
  code: string
  parent: number | null
  path_name?: string
  level?: number
  sort: number
  is_active: boolean
  remark: string
  /** 直接挂在该分类下的缺陷原因数量，不含下级分类 */
  reason_count?: number
  children?: DefectCategory[]
  created_at?: string
  updated_at?: string
}

export interface DefectReason {
  id?: number
  code: string
  name: string
  category: number | null
  category_name?: string
  severity: string
  severity_label?: string
  description: string
  cause_analysis: string
  responsible_dept: string
  suggest_action: string
  is_active: boolean
  remark: string
  created_by_name?: string
  created_at?: string
  updated_at?: string
}

export interface PageResult<T> {
  records: T[]
  total: number
  current: number
  pageSize: number
}

export const SEVERITY_OPTIONS = [
  { value: 'CRITICAL', label: '致命' },
  { value: 'MAJOR', label: '严重' },
  { value: 'MINOR', label: '轻微' },
]

/** 严重程度对应的标签颜色，致命红、严重橙、轻微蓝 */
export const SEVERITY_TAG_TYPE: Record<string, 'danger' | 'warning' | 'primary'> = {
  CRITICAL: 'danger',
  MAJOR: 'warning',
  MINOR: 'primary',
}

export const ACTIVE_OPTIONS = [
  { value: 'true', label: '启用' },
  { value: 'false', label: '停用' },
]

export function listReasons(params: Record<string, unknown>) {
  return request.get<unknown, { code: number; data: PageResult<DefectReason> }>(
    '/qc/defect/reasons/',
    { params },
  )
}

export function getReason(id: number) {
  return request.get<unknown, { code: number; data: DefectReason }>(`/qc/defect/reasons/${id}/`)
}

export function createReason(data: Partial<DefectReason>) {
  return request.post<unknown, { code: number; data: DefectReason }>('/qc/defect/reasons/', data)
}

export function updateReason(id: number, data: Partial<DefectReason>) {
  return request.put<unknown, { code: number; data: DefectReason }>(
    `/qc/defect/reasons/${id}/`,
    data,
  )
}

export function deleteReason(id: number) {
  return request.delete(`/qc/defect/reasons/${id}/`)
}

export function toggleReasonStatus(id: number) {
  return request.post<unknown, { code: number; data: { is_active: boolean } }>(
    `/qc/defect/reasons/${id}/toggle-status/`,
  )
}

export function nextReasonCode() {
  return request.get<unknown, { code: number; data: { code: string } }>(
    '/qc/defect/reasons/next-code/',
  )
}

export function getReasonOptions() {
  return request.get<
    unknown,
    {
      code: number
      data: {
        severities: { value: string; label: string }[]
        categories: string[]
        depts: string[]
      }
    }
  >('/qc/defect/reasons/options/')
}

/** 缺陷分类树。all=true 时连停用的分类一起返回（分类管理弹窗用） */
export function getCategoryTree(all = false) {
  return request.get<unknown, { code: number; data: DefectCategory[] }>(
    '/qc/defect/categories/tree/',
    { params: all ? { all: 1 } : {} },
  )
}

export function listCategories() {
  return request.get<unknown, { code: number; data: DefectCategory[] }>(
    '/qc/defect/categories/',
  )
}

export function createCategory(data: Partial<DefectCategory>) {
  return request.post<unknown, { code: number; data: DefectCategory }>(
    '/qc/defect/categories/',
    data,
  )
}

export function updateCategory(id: number, data: Partial<DefectCategory>) {
  return request.put<unknown, { code: number; data: DefectCategory }>(
    `/qc/defect/categories/${id}/`,
    data,
  )
}

export function deleteCategory(id: number) {
  return request.delete(`/qc/defect/categories/${id}/`)
}