/** 方案分类维护；复用方案下拉已使用的列表端点。 */
import type { PageResult, PlanCategory } from './qcPlan'
import request from './request'

export type PlanCategoryForm = Pick<PlanCategory, 'name' | 'code' | 'sort' | 'is_active'>
export type PlanCategoryRow = PlanCategoryForm & { id: number; plan_count: number }

export interface PlanCategoryQuery {
  page: number
  pageSize: number
  search?: string
  is_active?: boolean
}

const endpoint = '/qc/plan-categories/'

export function listPlanCategories(params: PlanCategoryQuery) {
  return request.get<unknown, { code: number; data: PageResult<PlanCategoryRow> }>(endpoint, { params })
}

export function createPlanCategory(data: PlanCategoryForm) {
  return request.post<unknown, PlanCategoryRow>(endpoint, data)
}

export function updatePlanCategory(id: number, data: Partial<PlanCategoryForm>) {
  return request.patch<unknown, PlanCategoryRow>(`${endpoint}${id}/`, data)
}

export function deletePlanCategory(id: number) {
  return request.delete(`${endpoint}${id}/`)
}
