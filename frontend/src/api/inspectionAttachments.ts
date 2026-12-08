import request from '@/api/request'

export interface InspectionAttachmentScope {
  inspectionId: number
  sampleId: number
  itemId: number
}

export interface InspectionAttachment {
  id: number
  filename: string
  content_type: string
  size: number
  uploaded_at: string
  uploaded_by: number | null
}

interface Envelope<T> { code: number; data: T }

function attachmentPath({ inspectionId, sampleId, itemId }: InspectionAttachmentScope, attachmentId?: number) {
  const base = `/qc/incoming/inspections/${inspectionId}/samples/${sampleId}/items/${itemId}/attachments/`
  return attachmentId === undefined ? base : `${base}${attachmentId}/`
}

export async function listInspectionAttachments(scope: InspectionAttachmentScope, signal?: AbortSignal) {
  const { data } = await request.get<unknown, Envelope<InspectionAttachment[]>>(attachmentPath(scope), { signal })
  if (!Array.isArray(data)) throw new Error('Invalid inspection attachments')
  return data
}

export async function uploadInspectionAttachment(scope: InspectionAttachmentScope, file: File, signal?: AbortSignal) {
  const form = new FormData()
  form.append('file', file)
  const { data } = await request.post<unknown, Envelope<InspectionAttachment>>(attachmentPath(scope), form, { signal, timeout: 120_000 })
  return data
}

export async function fetchInspectionAttachment(scope: InspectionAttachmentScope, attachmentId: number, signal?: AbortSignal) {
  return request.get<unknown, Blob>(attachmentPath(scope, attachmentId), { responseType: 'blob', signal, timeout: 120_000 })
}

export async function removeInspectionAttachment(scope: InspectionAttachmentScope, attachmentId: number, reason: string, signal?: AbortSignal) {
  await request.delete(attachmentPath(scope, attachmentId), { data: { reason }, signal })
}
