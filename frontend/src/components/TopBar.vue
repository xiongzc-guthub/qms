<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Grid, Search } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'
import { useUiStore } from '@/stores/ui'
import { modulePath, useModuleNavigation } from '@/composables/useModuleNavigation'
import { useLayoutPreferencesStore } from '@/stores/layoutPreferences'

const store = useUserStore()
const ui = useUiStore()
const router = useRouter()
const route = useRoute()
const layout = useLayoutPreferencesStore()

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

const { groups, allowedLayout } = useModuleNavigation()
const layoutPage = computed(() => route.path === '/home' || route.name === 'module-hub')
const layoutHint = computed(() => layout.error || (layout.loading ? '正在加载个人布局' : '调整个人布局'))

async function openLayout() {
  if (!layout.loaded) await layout.load()
  if (!layout.loaded) { if (layout.error) ElMessage.error(layout.error); return }
  if (!layoutPage.value) {
    const record = route.matched[route.matched.length - 1]
    const paths = [route.path.replace(/\/$/, ''), (record?.aliasOf ?? record)?.path]
    if (route.name === 'qc-item-library') paths.push('/qc/item-library', '/qc/plan/2')
    const group = groups.value.find((entry) => entry.children.some((menu) => paths.includes(menu.path)))
    await router.push(group ? modulePath(group.code) : '/home')
  }
  if (layoutPage.value) layout.begin()
}

async function saveLayout() {
  if (await layout.save(allowedLayout.value)) ElMessage.success('个人布局已保存')
  else if (layout.error) ElMessage.error(layout.error)
}

function querySearch(query: string, cb: (items: SearchItem[]) => void) {
  const kw = (query || '').trim().toLowerCase()
  const all: SearchItem[] = [{ value: '工作台', path: '/home', group: '' }]
  for (const group of groups.value) {
    for (const menu of group.children) all.push({ value: menu.name, path: menu.path, group: group.name })
  }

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
    <slot />
    <div class="qms-header__right">
      <!-- 功能搜索：输入名称或分组，回车/点选直达页面 -->
      <el-autocomplete
        v-model="keyword"
        class="qms-header__search"
        :fetch-suggestions="querySearch"
        :trigger-on-focus="true"
        :prefix-icon="Search"
        aria-label="搜索功能"
        popper-class="qms-top-search-popper"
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

      <el-tooltip v-if="!layout.editing" :content="layoutHint" placement="bottom" :show-after="250">
        <button class="qms-header__icon-btn layout-trigger" type="button" aria-label="调整个人布局" :disabled="layout.loading" @click="openLayout">
          <el-icon><Grid /></el-icon>
        </button>
      </el-tooltip>
      <div v-else class="layout-actions" role="group" aria-label="布局编辑操作">
        <el-tooltip :content="layout.error || '拖动模块或卡片，也可用旁边的方向按钮。'" placement="bottom">
          <el-button type="primary" size="small" :loading="layout.saving" @click="saveLayout">保存布局</el-button>
        </el-tooltip>
        <el-button link size="small" :disabled="layout.saving" @click="layout.cancel()">取消</el-button>
        <el-button link size="small" :disabled="layout.saving" @click="layout.reset()">恢复默认</el-button>
      </div>
      <span class="layout-announcement" role="status">{{ layout.error || layout.announcement }}</span>
      <span>{{ displayName }}</span>
      <el-tag v-for="r in store.user?.role_names || []" :key="r" size="small" type="info">{{ r }}</el-tag>
      <el-button link type="primary" @click="handleLogout">退出</el-button>
    </div>
  </header>
</template>

<style scoped>
.qms-header__brand, .qms-header__right { flex: 0 0 auto; }
.qms-header__search :deep(.el-input__wrapper) { padding-inline: 5px; }
.layout-trigger { border: 0; background: transparent; }
.layout-trigger:disabled { cursor: wait; opacity: 0.5; }
.layout-trigger:focus-visible { outline: 2px solid var(--el-color-primary); }
.layout-actions { display: flex; align-items: center; gap: 8px; }
.layout-actions :deep(.el-button + .el-button) { margin-left: 0; }
.layout-announcement { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
@media (max-width: 900px) {
  .qms-header { padding-inline: 10px; }
  .qms-header__right { gap: 8px; }
  .qms-header__right > .el-tag { display: none; }
}
@media (max-width: 680px) {
  .qms-header__brand > span, .qms-header__right > span:not(.el-tag) { display: none; }
}
:global(.qms-top-search-popper) { min-width: min(300px, calc(100vw - 24px)); }
</style>