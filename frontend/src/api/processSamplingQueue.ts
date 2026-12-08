import request from './request'

export interface ProcessSamplingQueueRow {
  source_row_id: string
  task_card_no: string
  shop_task_no: string
  product_code: string
  product_name: string
  product_spec: string
  process_code: string
  process_name: string
  source_created_at: string | null
}

interface ProcessSamplingQueueQuery {
  search: string
  page: number
  pageSize: number
}

interface ProcessSamplingQueueResponse {
  data: {
    records: ProcessSamplingQueueRow[]
    total: number
  }
}

export function listProcessSamplingQueue(params: ProcessSamplingQueueQuery) {
  return request.get<unknown, ProcessSamplingQueueResponse>('/qc/process/sampling/', { params })
}
