import request from './request'

/** 与项目其他接口一致的统一包装。 */
type Envelope<T> = { code: number; data: T }

export interface ColumnPreferenceItem {
  key: string
  label: string
  visible: boolean
}

export interface ColumnPreferenceRecord {
  page_key: string
  columns: ColumnPreferenceItem[]
  updated_at?: string
}

const base = '/prefs/columns/'

/** 当前登录账号保存的列设置（后端返回 {code:0,data:{items:[...]}}）。 */
export function listColumnPreferences() {
  return request.get<unknown, Envelope<{ items: ColumnPreferenceRecord[] }>>(base)
}

/** 按页面新增或覆盖当前账号的列设置；columns 只含 key、label、visible。 */
export function saveColumnPreference(data: { page_key: string; columns: ColumnPreferenceItem[] }) {
  return request.put<unknown, Envelope<ColumnPreferenceRecord>>(base, data)
}

/** 删除当前账号某页面的列设置，回到默认列。 */
export function deleteColumnPreference(pageKey: string) {
  return request.delete<unknown, Envelope<{ page_key: string }>>(base, { params: { page_key: pageKey } })
}