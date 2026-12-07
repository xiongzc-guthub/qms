<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'

const store = useUserStore()
const route = useRoute()
const router = useRouter()

function activate(path: string) {
  router.push(path)
}

function close(path: string) {
  store.closeTab(path)
  if (route.path === path) {
    const next = store.tabs[store.tabs.length - 1]
    router.push(next ? next.path : '/home')
  }
}
</script>

<template>
  <div class="qms-tabs">
    <div
      class="qms-tab"
      :class="{ 'is-active': route.path === '/home' }"
      @click="activate('/home')"
    >
      工作台
    </div>
    <div
      v-for="t in store.tabs"
      :key="t.path"
      class="qms-tab"
      :class="{ 'is-active': route.path === t.path }"
      @click="activate(t.path)"
    >
      <span>{{ t.title }}</span>
      <span class="qms-tab__close" @click.stop="close(t.path)">✕</span>
    </div>
  </div>
</template>
