<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'

const store = useUserStore()
const router = useRouter()
const loading = ref(false)
const form = reactive({ username: 'admin', password: '' })

async function submit() {
  if (!form.username || !form.password) {
    ElMessage.warning('请输入用户名与密码')
    return
  }
  loading.value = true
  try {
    await store.login(form.username, form.password)
    ElMessage.success('登录成功')
    router.push('/home')
  } catch (e: any) {
    const detail = e?.response?.data?.detail
    ElMessage.error(detail || '用户名或密码错误')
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
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="用户名">
          <el-input v-model="form.username" placeholder="请输入用户名" size="large" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input
            v-model="form.password"
            type="password"
            placeholder="请输入密码"
            size="large"
            show-password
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
    </div>
  </div>
</template>
