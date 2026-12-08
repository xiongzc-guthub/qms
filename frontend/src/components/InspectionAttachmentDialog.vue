<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  fetchInspectionAttachment, listInspectionAttachments, removeInspectionAttachment, uploadInspectionAttachment,
  type InspectionAttachment, type InspectionAttachmentScope,
} from '@/api/inspectionAttachments'

const visible = defineModel<boolean>({ required: true })
const props = defineProps<{
  scope: InspectionAttachmentScope
  sampleNumber: string | number
  itemName: string
  readonly: boolean
  camera?: boolean
}>()

const photoAccept = '.jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp'
const documentAccept = '.pdf,.xls,.xlsx,application/pdf,application/vnd.ms-excel,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
const photoName = /\.(?:jpe?g|png|webp)$/i
const fileName = /\.(?:jpe?g|png|webp|pdf|xlsx?)$/i
const maxBytes = 10 * 1024 * 1024
const maxFiles = 5
const reasonLimit = 500
const photoTypes = new Set(['image/jpeg', 'image/png', 'image/webp'])
const files = ref<InspectionAttachment[]>([])
const loading = ref(false)
const listError = ref('')
const actionError = ref('')
const saving = ref(false)
const transfer = ref<{ id: number; preview: boolean }>()
const removal = ref<InspectionAttachment>()
const removalReason = ref('')
const picker = ref<HTMLInputElement>()
const preview = ref<{ url: string; filename: string }>()
let session: AbortController | undefined
const formatter = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'short', timeStyle: 'short', hour12: false })

function message(value: unknown): string {
  if (typeof value === 'string') return value.trim().startsWith('<') ? '' : value.trim()
  if (value && typeof value === 'object') return Object.values(value).map(message).filter(Boolean).join('；')
  return ''
}

async function errorText(error: unknown, fallback: string) {
  let body = (error as { response?: { data?: unknown } } | null)?.response?.data
  if (body instanceof Blob && body.type.includes('json')) {
    try { body = JSON.parse(await body.text()) } catch { body = undefined }
  }
  if (body && typeof body === 'object') {
    const payload = body as { data?: unknown; detail?: unknown; msg?: unknown }
    return message(payload.data) || message(payload.detail) || message(payload.msg) || message(body) || fallback
  }
  return message(body) || fallback
}

function fileSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function formatTime(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : formatter.format(date)
}

function closePreview() {
  if (preview.value) URL.revokeObjectURL(preview.value.url)
  preview.value = undefined
}

function cancelRemoval() {
  removal.value = undefined
  removalReason.value = ''
}

function reset() {
  session?.abort()
  session = undefined
  files.value = []
  loading.value = false
  listError.value = ''
  actionError.value = ''
  saving.value = false
  transfer.value = undefined
  cancelRemoval()
  closePreview()
}

watch(() => [visible.value, props.scope.inspectionId, props.scope.sampleId, props.scope.itemId], () => {
  reset()
  if (visible.value) {
    session = new AbortController()
    void loadFiles()
  }
}, { immediate: true })
onBeforeUnmount(reset)

async function loadFiles() {
  const signal = session?.signal
  if (!signal || loading.value) return
  loading.value = true
  listError.value = ''
  try {
    const result = await listInspectionAttachments(props.scope, signal)
    if (!signal.aborted) files.value = result
  } catch (error) {
    const text = await errorText(error, '附件列表加载失败。')
    if (!signal.aborted) listError.value = text
  } finally {
    if (!signal.aborted) loading.value = false
  }
}

async function onPick(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  const signal = session?.signal
  if (!file || !signal || props.readonly || loading.value || listError.value || saving.value || removal.value) return
  actionError.value = ''
  // 按扩展名作快速反馈；移动浏览器的 MIME 可能为空，文件格式由服务端检查。
  if (!(props.camera ? photoName : fileName).test(file.name)) {
    actionError.value = props.camera ? '照片仅支持 JPEG、PNG、WEBP。' : '仅支持 JPEG、PNG、WEBP、PDF、XLS、XLSX。'
    return
  }
  if (!file.size || file.size > maxBytes) {
    actionError.value = '文件不能为空，且不能超过 10 MB。'
    return
  }
  if (files.value.length >= maxFiles) {
    actionError.value = '每个样本点检项最多保留 5 个附件。'
    return
  }
  saving.value = true
  try {
    const uploaded = await uploadInspectionAttachment(props.scope, file, signal)
    if (signal.aborted) return
    files.value = [...files.value, uploaded]
    ElMessage.success('附件已上传')
  } catch (error) {
    const text = await errorText(error, '上传失败。')
    if (!signal.aborted) actionError.value = text
  } finally {
    if (!signal.aborted) saving.value = false
  }
}

function startRemoval(file: InspectionAttachment) {
  if (props.readonly || saving.value) return
  actionError.value = ''
  removalReason.value = ''
  removal.value = file
}

async function confirmRemoval() {
  const signal = session?.signal
  const reason = removalReason.value.trim()
  if (!removal.value || !reason || reason.length > reasonLimit || !signal || props.readonly || saving.value) return
  const id = removal.value.id
  actionError.value = ''
  saving.value = true
  try {
    await removeInspectionAttachment(props.scope, id, reason, signal)
    if (signal.aborted) return
    files.value = files.value.filter((entry) => entry.id !== id)
    cancelRemoval()
    ElMessage.success('附件已移除')
  } catch (error) {
    const text = await errorText(error, '移除失败，附件及移除原因已保留。')
    if (!signal.aborted) actionError.value = text
  } finally {
    if (!signal.aborted) saving.value = false
  }
}

async function openFile(file: InspectionAttachment, showPhoto = false) {
  const signal = session?.signal
  if (!signal || transfer.value || saving.value || removal.value) return
  actionError.value = ''
  closePreview()
  transfer.value = { id: file.id, preview: showPhoto }
  try {
    const blob = await fetchInspectionAttachment(props.scope, file.id, signal)
    if (signal.aborted) return
    if (!(blob instanceof Blob) || !blob.size) throw new Error('Invalid attachment download')
    if (showPhoto) {
      if (!photoTypes.has(file.content_type)) return
      // 只允许已验证为位图的附件进入 img；文档一律下载。
      preview.value = { url: URL.createObjectURL(new Blob([blob], { type: file.content_type })), filename: file.filename }
    } else {
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = file.filename
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
    }
  } catch (error) {
    const text = await errorText(error, showPhoto ? '照片加载失败。' : '下载失败。')
    if (!signal.aborted) actionError.value = text
  } finally {
    if (!signal.aborted) transfer.value = undefined
  }
}
</script>

<template>
  <el-dialog v-model="visible" title="点检附件" width="min(620px, calc(100vw - 24px))" top="5vh" append-to-body destroy-on-close
    :close-on-click-modal="false" :show-close="false" :close-on-press-escape="!saving" :class="{ 'inspection-attachment--camera': camera }">
    <div class="attachment-dialog-body">
      <div class="attachment-heading">
        <div class="attachment-context">样本 {{ sampleNumber }} · {{ itemName }}</div>
        <el-tag v-if="readonly" type="info" size="small">只读</el-tag>
        <template v-else>
          <input ref="picker" type="file" hidden :accept="camera ? photoAccept : `${photoAccept},${documentAccept}`"
            :capture="camera ? 'environment' : undefined" @change="onPick" />
          <el-button type="primary" :loading="saving && !removal" :disabled="loading || !!listError || !!removal || !!transfer || files.length >= maxFiles"
            @click="picker?.click()">{{ camera ? '拍照' : '上传附件' }}</el-button>
        </template>
      </div>
      <p v-if="loading" class="attachment-state" role="status">正在加载附件…</p>
      <div v-else-if="listError" class="attachment-alert" role="alert">
        {{ listError }} <el-button link type="primary" @click="loadFiles">重试</el-button>
      </div>
      <p v-else-if="!files.length" class="attachment-state">暂无附件</p>
      <ul v-else class="attachment-list" aria-label="已保存附件">
        <li v-for="file in files" :key="file.id" class="attachment-row">
          <div class="attachment-info">
            <div class="attachment-name">{{ file.filename }}</div>
            <div class="attachment-meta">{{ fileSize(file.size) }} · {{ formatTime(file.uploaded_at) }}</div>
          </div>
          <div class="attachment-actions">
            <el-button v-if="photoTypes.has(file.content_type)" link type="primary" :aria-label="`预览${file.filename}`"
              :loading="transfer?.id === file.id && transfer.preview" :disabled="saving || !!transfer || !!removal" @click="openFile(file, true)">预览</el-button>
            <el-button link type="primary" :aria-label="`下载${file.filename}`" :loading="transfer?.id === file.id && !transfer.preview"
              :disabled="saving || !!transfer || !!removal" @click="openFile(file)">下载</el-button>
            <el-button v-if="!readonly" link type="danger" :aria-label="`移除${file.filename}`" :disabled="saving || !!transfer || !!removal"
              @click="startRemoval(file)">移除</el-button>
          </div>
        </li>
      </ul>
      <form v-if="removal && !readonly" class="attachment-removal" @submit.prevent="confirmRemoval">
        <p>移除「{{ removal.filename }}」？该操作与原因将留痕。</p>
        <el-input v-model="removalReason" :maxlength="reasonLimit" :disabled="saving" type="textarea" resize="vertical" show-word-limit
          aria-label="移除原因" placeholder="移除原因（必填）" />
        <div class="attachment-actions">
          <el-button :disabled="saving" @click="cancelRemoval">取消移除</el-button>
          <el-button type="danger" native-type="submit" :disabled="!removalReason.trim()" :loading="saving">确认移除</el-button>
        </div>
      </form>
      <p v-if="actionError" class="attachment-alert" role="alert">{{ actionError }}</p>
      <figure v-if="preview" class="attachment-preview">
        <img :src="preview.url" :alt="preview.filename" @error="actionError = '照片无法显示。'; closePreview()" />
        <figcaption><el-button link type="primary" @click="closePreview">关闭预览</el-button></figcaption>
      </figure>
    </div>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">关闭</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.attachment-dialog-body { display: grid; gap: 12px; max-height: 65dvh; overflow: auto; padding: 2px; }
.attachment-heading, .attachment-row { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.attachment-context, .attachment-name, .attachment-removal p, .attachment-alert { overflow-wrap: anywhere; }
.attachment-context, .attachment-name { font-weight: 600; color: var(--el-text-color-primary); }
.attachment-list { margin: 0; padding: 0; list-style: none; border-top: 1px solid var(--el-border-color-lighter); }
.attachment-row { padding: 6px 0; border-bottom: 1px solid var(--el-border-color-lighter); }
.attachment-info { min-width: 0; }
.attachment-meta, .attachment-state { color: var(--el-text-color-secondary); font-size: 13px; }
.attachment-state { margin: 0; padding: 10px 0; text-align: center; }
.attachment-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; flex-shrink: 0; }
.attachment-actions .el-button { margin: 0; }
.attachment-removal { display: grid; gap: 8px; }
.attachment-removal p, .attachment-alert { margin: 0; }
.attachment-alert { color: var(--el-color-danger-dark-2); }
.attachment-preview { margin: 0; text-align: center; }
.attachment-preview img { display: block; margin: auto; max-width: 100%; max-height: 36vh; object-fit: contain; }
:global(.inspection-attachment--camera .el-button) { min-height: 44px; }
:global(.inspection-attachment--camera .attachment-actions .el-button.is-link) { min-width: 44px; }
:global(.inspection-attachment--camera .el-textarea__inner) { font-size: 16px; }
@media (max-width: 540px) {
  .attachment-row { flex-wrap: wrap; }
  .attachment-info { flex: 1 0 100%; }
  .attachment-actions { margin-inline-start: auto; }
}
</style>
