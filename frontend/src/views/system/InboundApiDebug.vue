<template>
  <section class="debug-panel" aria-label="在线调试">
    <h3>在线调试</h3>
    <el-alert v-if="!enabled" title="此接口当前未启用，不能发送调试请求。" type="info" :closable="false"/>
    <el-form v-else label-position="top" :disabled="sending" @submit.prevent="send">
      <el-form-item v-if="!isAuth" label="Bearer 令牌" required><el-input v-model="token" type="password" autocomplete="off" aria-label="Bearer 令牌"/></el-form-item>
      <template v-if="isAuth">
        <el-form-item label="接口账号" required><el-input v-model="account" autocomplete="off" aria-label="调试接口账号"/></el-form-item>
        <el-form-item label="接口密码" required><el-input v-model="password" type="password" autocomplete="off" aria-label="调试接口密码"/></el-form-item>
      </template>
      <el-form-item v-else label="JSON 请求体" required><el-input v-model="body" type="textarea" :rows="8" aria-label="JSON 请求体" spellcheck="false"/></el-form-item>
      <el-button type="primary" native-type="submit" :loading="sending">发送请求</el-button>
    </el-form>
    <el-alert v-if="error" type="error" :title="error" :closable="false"/>
    <template v-if="status"><h4>实际返回 · HTTP {{ status }}</h4><pre>{{ result }}</pre></template>
  </section>
</template>
<script setup lang="ts">
import { computed, ref, watch, onUnmounted } from 'vue'
import { ElMessageBox } from 'element-plus'
const props = defineProps<{ path: string; enabled: boolean; example?: unknown }>()
const paths = new Set(['/api/v1/integration/inbound/token/', '/api/v1/integration/mes/purchase-arrivals/', ...['products','suppliers','personnel','processes'].map(x => `/api/v1/integration/inbound/master-data/${x}/`)])
const isAuth = computed(() => props.path === '/api/v1/integration/inbound/token/')
const account = ref(''), password = ref(''), token = ref(''), body = ref(''), error = ref(''), result = ref(''), status = ref(0), sending = ref(false)
let request: AbortController | undefined
let disposed = false
watch(() => props.path, () => { body.value = JSON.stringify(props.example ?? {}, null, 2) }, { immediate: true })
onUnmounted(() => { disposed = true; request?.abort(); account.value = password.value = token.value = result.value = ''; status.value = 0 })
async function send() {
  if (sending.value || !props.enabled || !paths.has(props.path)) return
  error.value = ''; status.value = 0; result.value = ''
  let payload: unknown
  if (isAuth.value) {
    if (!account.value || !password.value) { error.value = '请填写接口账号和密码。'; return }
    payload = {account:account.value,password:password.value}
  } else {
    if (!token.value.trim()) { error.value = '请填写统一鉴权签发的 Bearer 令牌。'; return }
    try { payload = JSON.parse(body.value) } catch { error.value = '请求体不是有效 JSON。'; return }
    if (typeof payload !== 'object' || payload === null || Array.isArray(payload)) { error.value = '请求体必须是 JSON 对象。'; return }
  }
  sending.value = true
  try {
    if (!isAuth.value) {
      try { await ElMessageBox.confirm('将向当前 QMS 环境发送真实请求，成功时可能新增或修改业务数据。确定继续？','确认调试',{type:'warning',confirmButtonText:'确认发送',cancelButtonText:'取消'}) }
      catch { return }
    }
    if (disposed) return
    request = new AbortController()
    const headers: Record<string,string> = { 'Content-Type': 'application/json' }
    if (!isAuth.value) headers.Authorization = `Bearer ${token.value.trim()}`
    const response = await fetch(props.path,{method:'POST',headers,body:JSON.stringify(payload),credentials:'omit',redirect:'error',cache:'no-store',signal:request.signal})
    status.value = response.status
    const data: unknown = await response.json().catch(() => null)
    result.value = data === null ? '响应不是 JSON。' : JSON.stringify(data,null,2)
  } catch { error.value = '请求未能完成，请检查 QMS 连接。' }
  finally { password.value = ''; sending.value = false; request = undefined }
}
</script>
<style scoped>
/* Hallmark · app utility · inherited Element Plus tokens */
/* Hallmark · separate documentation from live submission, with explicit write confirmation. */
.debug-panel { min-width: 0; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; padding: 10px; background: var(--el-fill-color-light); }
.el-alert { margin-block: 8px; }
</style>
