/** 检验项目库接口
 *
 * 后端挂载点：/api/v1/qc/item-library/（由主控在 config/urls.py 里 include）
 * 响应约定与 qcPlan.ts 一致：列表返回分页对象，详情/保存返回单条。
 */

import request from './request'

export interface QcItemLibrary {
  id?: number
  /** 项目编码，唯一，如 ITEM-0001 */
  code: string
  /** 检验项目名称，如 外观、尺寸、透光率 */
  name: string
  /** 项目分类，自由填写，如 外观类 / 尺寸类 / 性能类 */
  category: string
  /** 状态：ENABLED 启用 / DISABLED 停用 */
  status: string
  /** 状态中文标签，后端返回 */
  status_label?: string
  /** 判定标准，如 无划痕、公差±0.05mm */
  standard: string
  /** 检验工具，如 目视、千分尺、分光光度计 */
  tool: string
  /** 检验方法说明，可空 */
  method: string
  /** 数据类型：NUMERIC 数值 / TEXT 文本 / SELECT 选项 */
  value_type: string
  /** 数据类型中文标签，后端返回 */
  value_type_label?: string
  /** 上限，仅数值型有意义 */
  upper_limit: string | number | null
  /** 下限，仅数值型有意义 */
  lower_limit: string | number | null
  /** 单位，如 mm、%、Pcs */
  unit: string
  /** 是否关键项 */
  is_key: boolean
  /** 备注 */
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

export interface ValueTypeOption {
  value: string
  label: string
}

/** 新增/编辑弹窗用到的下拉选项，全部由后端 options/ 接口下发，前端不硬编码 */
export interface QcItemOptions {
  value_types: ValueTypeOption[]
  statuses: ValueTypeOption[]
  categories: string[]
  tools: string[]
  units: string[]
}

/** 状态选项兜底值：options 接口失败时页面仍然可用 */
export const STATUS_OPTIONS: ValueTypeOption[] = [
  { value: 'ENABLED', label: '启用' },
  { value: 'DISABLED', label: '停用' },
]

/** 数据类型兜底值 */
export const VALUE_TYPE_OPTIONS: ValueTypeOption[] = [
  { value: 'NUMERIC', label: '数值' },
  { value: 'TEXT', label: '文本' },
  { value: 'SELECT', label: '选项' },
]

export function listQcItems(params: Record<string, unknown>) {
  return request.get<unknown, { code: number; data: PageResult<QcItemLibrary> }>(
    '/qc/item-library/',
    { params },
  )
}

export function getQcItem(id: number) {
  return request.get<unknown, { code: number; data: QcItemLibrary }>(`/qc/item-library/${id}/`)
}

export function createQcItem(data: Partial<QcItemLibrary>) {
  return request.post<unknown, { code: number; data: QcItemLibrary }>('/qc/item-library/', data)
}

export function updateQcItem(id: number, data: Partial<QcItemLibrary>) {
  return request.put<unknown, { code: number; data: QcItemLibrary }>(
    `/qc/item-library/${id}/`,
    data,
  )
}

export function deleteQcItem(id: number) {
  return request.delete(`/qc/item-library/${id}/`)
}

/** 启用/停用切换，返回切换后的状态 */
export function toggleQcItemStatus(id: number) {
  return request.post<unknown, { code: number; data: { status: string; status_label: string } }>(
    `/qc/item-library/${id}/toggle-status/`,
  )
}

/** 取下一个可用编码，如 ITEM-0001 */
export function nextQcItemCode() {
  return request.get<unknown, { code: number; data: { code: string } }>(
    '/qc/item-library/next-code/',
  )
}

/** 取数据类型、分类、工具、单位等下拉选项 */
export function getQcItemOptions() {
  return request.get<unknown, { code: number; data: QcItemOptions }>('/qc/item-library/options/')
}