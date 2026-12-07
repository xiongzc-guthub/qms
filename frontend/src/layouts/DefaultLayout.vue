<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import SideNav from '@/components/SideNav.vue'
import TopBar from '@/components/TopBar.vue'
import CapsuleTabs from '@/components/CapsuleTabs.vue'
import { useUiStore } from '@/stores/ui'

const route = useRoute()
const router = useRouter()
const store = useUserStore()
const ui = useUiStore()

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
  // 工作台是固定标签，由 CapsuleTabs 常驻，不在路由变化时重复登记，
  // 否则从其他页面点回工作台会多出一个可关闭的「工作台」标签
  if (to.path === '/home') return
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
          <!-- :key 绑定刷新计数器：顶栏点「刷新」时只重挂载当前页面，标签页不丢 -->
          <router-view :key="ui.refreshKey" />
        </div>
      </div>
    </div>
  </div>
</template>
