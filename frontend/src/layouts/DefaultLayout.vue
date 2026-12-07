<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import SideNav from '@/components/SideNav.vue'
import TopBar from '@/components/TopBar.vue'
import CapsuleTabs from '@/components/CapsuleTabs.vue'

const route = useRoute()
const router = useRouter()
const store = useUserStore()

// 顶部胶囊标签：随路由变化自动登记
const currentTitle = computed(() => {
  const found = store.menus.find((m) => m.path === route.path)
  return (found?.name as string) || (route.meta.title as string) || '工作台'
})

if (route.path !== '/home') {
  store.openTab(route.path, currentTitle.value)
}

router.afterEach((to) => {
  if (to.path === '/login') return
  const found = store.menus.find((m) => m.path === to.path)
  const title = found?.name || (to.meta.title as string) || '工作台'
  store.openTab(to.path, title)
})
</script>

<template>
  <div class="qms-layout">
    <TopBar />
    <div class="qms-body">
      <SideNav />
      <div style="flex: 1; display: flex; flex-direction: column; min-width: 0">
        <CapsuleTabs />
        <div class="qms-main">
          <router-view />
        </div>
      </div>
    </div>
  </div>
</template>
