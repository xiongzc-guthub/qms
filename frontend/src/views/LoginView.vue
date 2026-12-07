<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'

const store = useUserStore()
const router = useRouter()
const loading = ref(false)
const form = reactive({ username: 'admin', password: '' })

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
    if (!result.user.must_change_password) ElMessage.success('登录成功')
    await router.replace(result.user.must_change_password ? '/change-password' : '/home')
  } catch (e: any) {
    ElMessage.error(friendlyError(e))
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="qms-login">
    <div class="qms-login__brand">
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
      <div class="qms-login__title">账号登录</div>
      <el-form label-position="top" autocomplete="off" @submit.prevent>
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
            autocomplete="new-password"
            spellcheck="false"
            @keyup.enter="submit"
          />
        </el-form-item>
        <el-button
          class="qms-login__btn"
          type="primary"
          :loading="loading"
          @click="submit"
        >
          登 录
        </el-button>
      </el-form>
      <div style="margin-top: 16px; font-size: 12px; color: #989898; line-height: 1.8">
        本地开发默认账号：admin / Admin@123456（A 大写）<br />
        密码区分大小写，粘贴后请留意首尾是否带空格
      </div>
    </div>
  </div>
</template>
