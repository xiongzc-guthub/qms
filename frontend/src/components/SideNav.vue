<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'

const store = useUserStore()
const route = useRoute()
const router = useRouter()

// 一级菜单与二级菜单分组渲染
const groups = computed(() => {
  const tops = store.menus.filter((m) => !m.parent)
  return tops.map((top) => ({
    ...top,
    children: store.menus.filter((m) => m.parent === top.id),
  }))
})

function go(path: string) {
  if (!path) return
  router.push(path)
}
</script>

<template>
  <aside class="qms-sider">
    <div class="qms-menu-item" :class="{ 'is-active': route.path === '/home' }" @click="go('/home')">
      <el-icon><HomeFilled /></el-icon>
      <span>工作台</span>
    </div>
    <template v-for="g in groups" :key="g.id">
      <div class="qms-sider__group">{{ g.name }}</div>
      <div
        v-for="c in g.children"
        :key="c.id"
        class="qms-menu-item qms-menu-child"
        :class="{ 'is-active': route.path === c.path }"
        @click="go(c.path)"
      >
        <span>{{ c.name }}</span>
      </div>
    </template>
  </aside>
</template>
