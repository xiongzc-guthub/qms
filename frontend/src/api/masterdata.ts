/** 物料主数据接口 */
import request from './request'

export interface MaterialCategory {
  id: number
  name: string
  code: string
  parent: number | null
  path_name?: string
  level?: number
  sort: number
  is_active: boolean
  material_count?: number
  children?: MaterialCategory[]
}

export interface Material {
  id?: number
  code: string
  name: string
  material_type: string
  material_type_label?: string
  spec: string
  drawing_no: string
  category: number | null
  category_name?: string
  brand: string
  unit: string
  unit_convert: string
  net_weight: number | null
  gross_weight: number | null
  is_free_pass: boolean
  is_key_part: boolean
  need_serial: boolean
  aql_level: string
  shelf_life_days: number | null
  default_plan: number | null
  status: string
  status_label?: string
  effective_date: string | null
  expire_date: string | null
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

export const MATERIAL_TYPE_OPTIONS = [
  { value: 'RAW', label: '原材料' },
  { value: 'SEMI', label: '半成品' },
  { value: 'FINISHED', label: '成品' },
  { value: 'AUX', label: '辅料' },
  { value: 'PACKING', label: '包材' },
]

export const STATUS_OPTIONS = [
  { value: 'DRAFT', label: '草稿' },
  { value: 'ENABLED', label: '启用' },
  { value: 'DISABLED', label: '停用' },
]

export function listMaterials(params: Record<string, unknown>) {
  return request.get<unknown, { code: number; data: PageResult<Material> }>('/md/materials/', { params })
}

export function getMaterial(id: number) {
  return request.get<unknown, { code: number; data: Material }>(`/md/materials/${id}/`)
}

export function createMaterial(data: Partial<Material>) {
  return request.post<unknown, { code: number; data: Material }>('/md/materials/', data)
}

export function updateMaterial(id: number, data: Partial<Material>) {
  return request.put<unknown, { code: number; data: Material }>(`/md/materials/${id}/`, data)
}

export function deleteMaterial(id: number) {
  return request.delete(`/md/materials/${id}/`)
}

export function toggleMaterialStatus(id: number) {
  return request.post<unknown, { code: number; data: { status: string } }>(
    `/md/materials/${id}/toggle-status/`,
  )
}

export function nextMaterialCode(materialType: string) {
  return request.get<unknown, { code: number; data: { code: string } }>(
    '/md/materials/next-code/',
    { params: { material_type: materialType } },
  )
}

export function getMaterialOptions() {
  return request.get<
    unknown,
    { code: number; data: { material_types: { value: string; label: string }[]; units: string[] } }
  >('/md/materials/options/')
}

export function listCategories() {
  return request.get<unknown, { code: number; data: MaterialCategory[] }>('/md/categories/')
}

export function getCategoryTree() {
  return request.get<unknown, { code: number; data: MaterialCategory[] }>('/md/categories/tree/')
}

export function createCategory(data: Partial<MaterialCategory>) {
  return request.post<unknown, { code: number; data: MaterialCategory }>('/md/categories/', data)
}

export function updateCategory(id: number, data: Partial<MaterialCategory>) {
  return request.put<unknown, { code: number; data: MaterialCategory }>(`/md/categories/${id}/`, data)
}

export function deleteCategory(id: number) {
  return request.delete(`/md/categories/${id}/`)
}