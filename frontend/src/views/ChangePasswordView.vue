<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { pdaReturnTo } from '@/composables/usePdaAccess'
import { ElMessage } from 'element-plus'
import { changePassword } from '@/api/auth'
import { useUserStore } from '@/stores/user'

const user = useUserStore()
const router = useRouter()
const route = useRoute()
const loginTarget = () => {
  const redirect = pdaReturnTo(route.query.redirect)
  return { path: '/login', query: redirect ? { redirect } : {} }
}
const fields = reactive({ old: '', next: '', confirmation: '' })
const error = ref('')
const saving = ref(false)

function message(value: unknown): string {
  if (Array.isArray(value)) return value.map(message).filter(Boolean).join('；')
  if (value && typeof value === 'object') return Object.values(value).map(message).filter(Boolean).join('；')
  return typeof value === 'string' && !value.startsWith('<') ? value : ''
}

async function save() {
  if (saving.value) return
  if (!fields.old || !fields.next || !fields.confirmation) { error.value = '请填写全部密码项。'; return }
  if (fields.next !== fields.confirmation) { error.value = '两次输入的新密码不一致。'; return }
  if (fields.old === fields.next) { error.value = '新密码不能与当前密码相同。'; return }
  saving.value = true
  error.value = ''
  try {
    await changePassword(fields.old, fields.next)
    Object.assign(fields, { old: '', next: '', confirmation: '' })
    user.clearSession()
    ElMessage.success('密码已更新，请用新密码重新登录。')
    await router.replace(loginTarget())
  } catch (err) {
    const body = (err as { response?: { data?: unknown } })?.response?.data
    error.value = message(body) || '修改失败，请检查当前密码后重试。'
  } finally { saving.value = false }
}

async function exit() {
  await user.logout()
  await router.replace(loginTarget())
}
</script>

<template>
  <main class="qms-password" aria-labelledby="password-title">
    <section class="qms-password__form">
      <h1 id="password-title">设置新密码</h1>
      <p>{{ user.user?.must_change_password ? '账号首次启用或密码已重置。请更新密码后再进入 QMS。' : '修改密码后，请用新密码重新登录。' }}</p>
      <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />
      <el-form label-position="top" :disabled="saving" @submit.prevent="save">
        <el-form-item label="当前密码" required><el-input v-model="fields.old" type="password" show-password autocomplete="current-password" maxlength="128" aria-label="当前密码" /></el-form-item>
        <el-form-item label="新密码" required><el-input v-model="fields.next" type="password" show-password autocomplete="new-password" maxlength="128" aria-label="新密码" /></el-form-item>
        <el-form-item label="确认新密码" required><el-input v-model="fields.confirmation" type="password" autocomplete="new-password" maxlength="128" aria-label="确认新密码" /></el-form-item>
        <el-button type="primary" native-type="submit" :loading="saving">保存新密码</el-button>
        <el-button text :disabled="saving" @click="exit">返回登录</el-button>
      </el-form>
    </section>
  </main>
</template>

<style scoped>
.qms-password { min-height: 100dvh; display: grid; place-items: center; padding: 24px; box-sizing: border-box; background: var(--el-fill-color-light); }
.qms-password__form { width: min(100%, 420px); box-sizing: border-box; padding: 24px; background: var(--el-bg-color); border: 1px solid var(--el-border-color-lighter); border-radius: 6px; }
.qms-password__form h1 { margin: 0 0 8px; font-size: 20px; }
.qms-password__form p { margin: 0 0 18px; color: var(--el-text-color-secondary); }
.qms-password__form :deep(.el-alert) { margin-bottom: 12px; }
</style>
