<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { pdaReturnTo } from '@/composables/usePdaAccess'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'

const store = useUserStore()
const router = useRouter()
const route = useRoute()
const pdaTarget = computed(() => pdaReturnTo(route.query.redirect))
const loading = ref(false)
const form = reactive({ username: pdaTarget.value ? '' : 'admin', password: '' })

// 把后端的英文报错转成中文，避免用户看不懂到底哪一栏错了
function friendlyError(e: any): string {
  const raw = e?.response?.data?.detail || ''
  if (!raw) return '登录失败，请检查网络或后端服务是否已启动'
  const text = String(raw).toLowerCase()
  if (text.includes('no active account')) return '用户名或密码错误（注意区分大小写）'
  if (text.includes('inactive')) return '该账号已停用，请联系管理员'
  return String(raw)
}

async function submit() {
  if (loading.value) return
  const username = form.username.trim()
  const password = form.password

  if (!username || !password) {
    ElMessage.warning('请输入用户名与密码')
    return
  }
  loading.value = true
  try {
    const result = await store.login(username, password)
    form.password = ''
    if (!result.user.must_change_password && !pdaTarget.value) ElMessage.success('登录成功')
    const redirect = pdaTarget.value
    await router.replace(result.user.must_change_password
      ? { path: '/change-password', query: redirect ? { redirect } : {} }
      : redirect || '/home')
  } catch (e: any) {
    ElMessage.error(friendlyError(e))
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="qms-login" :class="{ 'qms-login--pda': pdaTarget }">
    <div v-if="!pdaTarget" class="qms-login__brand">
      <h1>QMS 质量管理系统</h1>
      <p>
        面向质量部的检验与问题闭环平台<br />
        质检方案 · 质检单 · 缺陷 · 报废 · 质量问题 · 稽核
      </p>
      <p style="margin-top: 24px; font-size: 12px; color: #989898">
        v0.1.0 · W1 骨架版
      </p>
    </div>
    <div class="qms-login__panel">
      <div class="qms-login__title">{{ pdaTarget ? 'QMS PDA 登录' : '账号登录' }}</div>
      <el-form label-position="top" autocomplete="off" @submit.prevent="submit">
        <el-form-item label="用户名">
          <el-input
            v-model="form.username"
            placeholder="请输入用户名"
            size="large"
            autocomplete="username"
            spellcheck="false"
          />
        </el-form-item>
        <el-form-item label="密码">
          <el-input
            v-model="form.password"
            type="password"
            placeholder="请输入密码"
            size="large"
            show-password
            autocomplete="current-password"
            spellcheck="false"
          />
        </el-form-item>
        <el-button
          class="qms-login__btn"
          type="primary"
          :loading="loading"
          native-type="submit"
        >
          登 录
        </el-button>
      </el-form>
      <div style="margin-top: 16px; font-size: 12px; color: #989898; line-height: 1.8">
        请使用管理员分配的 QMS 账号。密码区分大小写。
      </div>
    </div>
  </div>
</template>

<style scoped>
.qms-login--pda { box-sizing: border-box; height: 100dvh; overflow: auto; align-items: safe center; justify-content: center; padding: 24px; background: #f3f7fb; }
.qms-login--pda .qms-login__panel { width: min(100%, 400px); flex: 0 1 auto; min-width: 0; box-sizing: border-box; padding: 22px; background: #fff; border-radius: 12px; }
.qms-login--pda .qms-login__btn { width: 100%; }
.qms-login--pda :deep(input) { min-height: 44px; font-size: 16px; }
@media (max-width: 620px) {
  .qms-login:not(.qms-login--pda) { height: 100dvh; overflow: auto; flex-direction: column; padding: 20px; box-sizing: border-box; }
  .qms-login__brand { flex: 0 0 auto; padding: 20px 0; }
  .qms-login__brand h1 { font-size: 22px; }
  .qms-login__panel { width: 100%; flex: 0 0 auto; padding: 20px 0; }
  .qms-login__btn { width: 100%; }
}
</style>
