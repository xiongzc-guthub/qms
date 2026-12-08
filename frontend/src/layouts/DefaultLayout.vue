<script setup lang="ts">
import { computed, watch } from 'vue'
import { ArrowLeft } from '@element-plus/icons-vue'
import { useRoute } from 'vue-router'
import { modulePath, useModuleNavigation } from '@/composables/useModuleNavigation'
import { useUserStore } from '@/stores/user'
import SideNav from '@/components/SideNav.vue'
import TopBar from '@/components/TopBar.vue'
import CapsuleTabs from '@/components/CapsuleTabs.vue'
import { useUiStore } from '@/stores/ui'

const route = useRoute()
const store = useUserStore()
const ui = useUiStore()
const { groups } = useModuleNavigation()

const showSideNav = computed(() => route.path === '/home' || route.name === 'module-hub')
const activeFunction = computed(() => {
  if (showSideNav.value) return

  // 按授权后的菜单定位模块，兼容业务页的旧地址。占位页也用实际路径区分。
  const record = route.matched[route.matched.length - 1]
  const canonicalPath = record?.aliasOf?.path ?? record?.path
  const paths = [route.path.replace(/\/$/, ''), canonicalPath]
  // 同一业务页兼容菜单中仍使用旧别名的部署。
  if (route.name === 'qc-plan') paths.push('/qc/plan', '/qc/plan/1')
  if (route.name === 'qc-item-library') paths.push('/qc/item-library', '/qc/plan/2')
  for (const path of paths) {
    if (!path) continue
    for (const group of groups.value) {
      const item = group.children.find((child) => child.path === path)
      if (item) return { group, item }
    }
  }
})
const returnTo = computed(() => {
  const group = activeFunction.value?.group
  return group ? modulePath(group.code) : '/home'
})

// 功能和模块入口保留独立标签；工作台仍由固定标签负责。
watch(() => route.path, (path) => {
  if (path === '/login' || path === '/home') return
  const title = route.name === 'module-hub'
    ? groups.value.find((group) => group.code === route.params.moduleCode)?.name
    : activeFunction.value?.item.name ?? store.menus.find((menu) => menu.parent && menu.path === path)?.name
  store.openTab(path, title || (route.meta.title as string) || '工作台')
}, { immediate: true })
</script>

<template>
  <div class="qms-layout">
    <TopBar>
      <RouterLink
        v-if="!showSideNav"
        class="workspace__back"
        :to="returnTo"
        :aria-label="activeFunction ? `返回模块：${activeFunction.group.name}` : '返回工作台'"
      >
        <ArrowLeft aria-hidden="true" />
        {{ activeFunction ? '返回模块' : '返回工作台' }}
      </RouterLink>
      <CapsuleTabs class="workspace__capsules" />
    </TopBar>
    <div class="qms-body">
      <SideNav v-if="showSideNav" />
      <div class="workspace">
        <div class="qms-main">
          <!-- :key 绑定刷新计数器：顶栏点「刷新」时只重挂载当前页面，标签页不丢 -->
          <router-view :key="$route.meta.workType ? `${$route.meta.workType}:${ui.refreshKey}` : ui.refreshKey" />
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.workspace {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.workspace__capsules {
  flex: 1 1 0;
  min-width: 0;
  background: transparent;
}

.workspace__back {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 4px;
  min-height: 28px;
  margin-inline-start: 12px;
  padding: 0 8px;
  border-radius: 4px;
  color: var(--el-color-primary-dark-2);
  font-size: 13px;
  text-decoration: none;
  white-space: nowrap;
}

.workspace__back svg {
  width: 14px;
  height: 14px;
}

.workspace__back:hover {
  background: var(--el-color-primary-light-9);
}

.workspace__back:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 2px;
}
</style>
