<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'

const store = useUserStore()
const router = useRouter()

const displayName = computed(() => store.user?.name || store.user?.username || '未登录')

async function handleLogout() {
  await store.logout()
  router.push('/login')
}
</script>

<template>
  <header class="qms-header">
    <div class="qms-header__brand">
      <el-icon><Files /></el-icon>
      <span>QMS 质量管理系统</span>
    </div>
    <div class="qms-header__spacer" />
    <div class="qms-header__right">
      <span>{{ displayName }}</span>
      <el-tag v-for="r in store.user?.role_names || []" :key="r" size="small" type="info">{{ r }}</el-tag>
      <el-button link type="primary" @click="handleLogout">退出</el-button>
    </div>
  </header>
</template>
