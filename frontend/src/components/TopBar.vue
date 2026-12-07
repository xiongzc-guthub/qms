<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Search } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { useUiStore } from '@/stores/ui'

const store = useUserStore()
const ui = useUiStore()
const router = useRouter()

const displayName = computed(() => store.user?.name || store.user?.username || '未登录')

// ————— 顶栏功能搜索 —————
// 只搜当前账号有权限的菜单（store.menus 就是登录接口返回的已授权菜单），
// 选中后直接跳转；跳过去以后胶囊标签页会自动新增，逻辑在 DefaultLayout 里。
interface SearchItem {
  value: string
  path: string
  group: string
}

const keyword = ref('')
const refreshing = ref(false)

function groupNameOf(parentId: number | null) {
  return store.menus.find((m) => m.id === parentId)?.name || ''
}

function querySearch(query: string, cb: (items: SearchItem[]) => void) {
  const kw = (query || '').trim().toLowerCase()
  const all: SearchItem[] = [{ value: '工作台', path: '/home', group: '' }]
  store.menus
    .filter((m) => m.parent && m.path)
    .forEach((m) => all.push({ value: m.name, path: m.path, group: groupNameOf(m.parent) }))

  const hit = kw
    ? all.filter(
        (i) => i.value.toLowerCase().includes(kw) || i.group.toLowerCase().includes(kw),
      )
    : all
  cb(hit.slice(0, 30))
}

function handleSelect(item: Record<string, unknown>) {
  const path = item?.path as string
  if (!path) return
  router.push(path)
  keyword.value = ''
}

// ————— 刷新当前页面 —————
// 只让内容区重挂载，不动标签页和登录态（见 stores/ui.ts 注释）
function refreshPage() {
  refreshing.value = true
  ui.triggerRefresh()
  window.setTimeout(() => {
    refreshing.value = false
  }, 400)
}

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
      <!-- 功能搜索：输入名称或分组，回车/点选直达页面 -->
      <el-autocomplete
        v-model="keyword"
        class="qms-header__search"
        :fetch-suggestions="querySearch"
        :trigger-on-focus="true"
        :prefix-icon="Search"
        placeholder="搜索功能"
        size="small"
        clearable
        @select="handleSelect"
      >
        <template #default="{ item }">
          <div class="qms-search-item">
            <span class="qms-search-item__name">{{ item.value }}</span>
            <span v-if="item.group" class="qms-search-item__group">{{ item.group }}</span>
          </div>
        </template>
      </el-autocomplete>

      <!-- 刷新当前页面 -->
      <el-tooltip content="刷新当前页面" placement="bottom" :show-after="300">
        <div
          class="qms-header__icon-btn"
          :class="{ 'is-spinning': refreshing }"
          @click="refreshPage"
        >
          <el-icon><Refresh /></el-icon>
        </div>
      </el-tooltip>

      <span>{{ displayName }}</span>
      <el-tag v-for="r in store.user?.role_names || []" :key="r" size="small" type="info">{{ r }}</el-tag>
      <el-button link type="primary" @click="handleLogout">退出</el-button>
    </div>
  </header>
</template>