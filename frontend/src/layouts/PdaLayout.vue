<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { ArrowLeft, SwitchButton } from '@element-plus/icons-vue'
import '@/styles/pda.css'

const route = useRoute()
const router = useRouter()
const account = useUserStore()
const online = ref(navigator.onLine)
const busy = ref(false)
const connectionChanged = () => { online.value = navigator.onLine }
onMounted(() => {
  window.addEventListener('online', connectionChanged)
  window.addEventListener('offline', connectionChanged)
})
onUnmounted(() => {
  window.removeEventListener('online', connectionChanged)
  window.removeEventListener('offline', connectionChanged)
})

async function signOut() {
  if (busy.value || !window.confirm('确认退出 QMS？当前未保存的输入不会保留。')) return
  busy.value = true
  const redirect = route.fullPath
  try {
    // 跳转先经过业务页的离开保护，取消后不清除当前会话。
    const failure = await router.replace({ path: '/login', query: { redirect } })
    if (!failure) await account.logout()
  } finally { busy.value = false }
}
</script>

<template>
  <div class="pda-shell">
    <header class="pda-shell__header">
      <div class="pda-shell__bar">
        <RouterLink v-if="route.name !== 'pda-home'" to="/pda" class="pda-shell__link" aria-label="返回 PDA 首页"><ArrowLeft class="pda-shell__icon" aria-hidden="true" />首页</RouterLink>
        <h1 class="pda-shell__heading">{{ route.name === 'pda-home' ? 'QMS 移动作业' : route.meta.title }}</h1>
        <button type="button" :disabled="busy" @click="signOut"><SwitchButton class="pda-shell__icon" aria-hidden="true" />退出</button>
      </div>
    </header>
    <main class="pda-shell__content">
      <p v-if="!online" class="pda-shell__offline" role="alert">当前设备已断网。未确认保存的数据不会自动补传，请联网后核对再操作。</p>
      <RouterView />
    </main>
  </div>
</template>
