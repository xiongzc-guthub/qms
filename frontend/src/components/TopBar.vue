<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowDown, Grid, InfoFilled, Lock, Search, SwitchButton, UserFilled } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useUserStore } from '@/stores/user'
import { fetchAppVersion, type AppVersion } from '@/api/auth'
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

// ————— 当前登录人员菜单 —————
const versionVisible = ref(false)
const version = ref<AppVersion>(), versionError = ref('')

async function openVersion() {
  versionVisible.value = true
  if (version.value || versionError.value) return
  try {
    version.value = (await fetchAppVersion()).data
  } catch {
    versionError.value = '版本信息读取失败，请稍后重试。'
  }
}

async function handleUserCommand(command: string) {
  if (command === 'version') { await openVersion(); return }
  if (command === 'password') { void router.push({ name: 'change-password' }); return }
  if (command !== 'logout') return
  try {
    await ElMessageBox.confirm('退出后需要重新登录，当前未保存的填写内容会丢失。', '退出登录', {
      type: 'warning', confirmButtonText: '退出登录', cancelButtonText: '取消',
    })
  } catch { return }
  await store.logout()
  void router.push('/login')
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
      <el-dropdown trigger="click" placement="bottom-end" @command="handleUserCommand">
        <button type="button" class="qms-header__user" aria-label="当前登录人员菜单">
          <el-icon class="qms-header__user-icon"><UserFilled /></el-icon>
          <span class="qms-header__user-name">{{ displayName }}</span>
          <el-icon class="qms-header__user-caret"><ArrowDown /></el-icon>
        </button>
        <template #dropdown>
          <el-dropdown-menu>
            <div class="qms-user-summary">
              <strong>{{ displayName }}</strong>
              <span v-if="store.user?.username && store.user.username !== displayName" class="muted">{{ store.user.username }}</span>
              <span v-if="store.user?.dept_name" class="muted">{{ store.user.dept_name }}</span>
              <span v-for="r in store.user?.role_names || []" :key="r" class="qms-user-summary__role">{{ r }}</span>
            </div>
            <el-dropdown-item command="version" divided><el-icon><InfoFilled /></el-icon>版本号</el-dropdown-item>
            <el-dropdown-item command="password"><el-icon><Lock /></el-icon>修改密码</el-dropdown-item>
            <el-dropdown-item command="logout" divided><el-icon><SwitchButton /></el-icon>退出登录</el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
    </div>
  </header>
  <el-dialog v-model="versionVisible" title="版本号" width="min(420px, 92vw)">
    <dl class="qms-version">
      <dt>系统版本</dt><dd>{{ version?.version || '—' }}</dd>
      <dt>前端版本</dt><dd>{{ version?.frontend || '—' }}</dd>
      <dt>运行环境</dt><dd>{{ version?.environment || '—' }}</dd>
      <dt>后端框架</dt><dd>{{ version ? `Django ${version.django}` : '—' }}</dd>
    </dl>
    <el-alert v-if="versionError" type="error" :title="versionError" :closable="false"/>
    <template #footer><el-button type="primary" @click="versionVisible = false">关闭</el-button></template>
  </el-dialog>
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
.qms-header__user { display: inline-flex; align-items: center; gap: 6px; border: 0; background: none; cursor: pointer; padding: 4px 6px; border-radius: 4px; color: var(--el-text-color-regular); font-size: 13px; }
.qms-header__user:hover { background: var(--el-fill-color-light); }
.qms-header__user:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: 1px; }
.qms-header__user-name { max-width: 140px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.qms-header__user-caret { font-size: 12px; color: var(--el-text-color-secondary); }
.qms-user-summary { display: flex; flex-direction: column; gap: 2px; padding: 6px 12px 8px; min-width: 180px; }
.qms-user-summary .muted { color: var(--el-text-color-secondary); font-size: 12px; }
.qms-user-summary__role { display: inline-block; margin-top: 2px; font-size: 12px; color: var(--el-color-primary); }
.qms-version { display: grid; grid-template-columns: 84px minmax(0, 1fr); gap: 8px; margin: 0; }
.qms-version dt { color: var(--el-text-color-secondary); }
.qms-version dd { margin: 0; overflow-wrap: anywhere; }
</style>