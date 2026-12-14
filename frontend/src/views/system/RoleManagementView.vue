<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import request, { unwrapDetail } from '@/api/request'
import TableColumnSettings from '@/components/TableColumnSettings.vue'
import { useTableColumns } from '@/composables/useTableColumns'
import { useUserStore } from '@/stores/user'

const endpoint = '/roles/'
interface Role {
  id: number; code: string; name: string; remark: string; is_active: boolean;
  menu_ids: number[]; menu_codes: string[]; user_count: number; is_system: boolean; is_current_user_role: boolean;
}
interface MenuNode {
  id: number; code: string; name: string; path: string; parent: number | null; menu_type: 'MENU' | 'BUTTON';
  sort: number; is_visible: boolean; children: MenuNode[];
}
interface Page<T> { records: T[]; total: number; current: number; pageSize: number }
interface Envelope<T> { code: number; msg?: string; data: T }
interface TreeHandle { setCheckedKeys: (keys: number[]) => void; filter: (value: string) => void }
interface RoleFields { code: string; name: string; remark: string; is_active: boolean; menu_ids: number[] }
const blankForm = (): RoleFields => ({ code: '', name: '', remark: '', is_active: true, menu_ids: [] })
const query = reactive({ search: '', is_active: '' })
const applied = ref({ ...query })
const rows = ref<Role[]>([])
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const user = useUserStore()
const columnSettings = useTableColumns({
  accountKey: () => user.user?.id, pageKey: 'sys-roles',
  columns: [
    { key: 'id', label: '编号', minWidth: 72 },
    { key: 'code', label: '角色编码', minWidth: 132 },
    { key: 'name', label: '角色名称', minWidth: 180 },
    { key: 'is_active', label: '启用状态', minWidth: 98 },
    { key: 'menu_count', label: '绑定资源', minWidth: 136 },
    { key: 'user_count', label: '关联账号数', minWidth: 100 },
    { key: 'remark', label: '备注', minWidth: 135 },
  ],
})
const visibleColumns = columnSettings.visibleColumns
const loading = ref(false)
const error = ref('')
const forbidden = ref(false)
const operation = ref(false)
const editor = reactive({ visible: false, role: null as Role | null, loading: false, ready: false, saving: false, error: '', term: '' })
const form = reactive(blankForm())
const tree = ref<MenuNode[]>([])
const treeView = ref<TreeHandle>()
const showMenus = ref(false)
let listAbort: AbortController | undefined
let editorAbort: AbortController | undefined

const isProtected = computed(() => !!(editor.role?.is_system || editor.role?.is_current_user_role))
const menuIndex = computed(() => {
  const index = new Map<number, MenuNode>()
  function add(nodes: MenuNode[]) { for (const node of nodes) { index.set(node.id, node); add(node.children ?? []) } }
  add(tree.value)
  return index
})

function parseError(err: unknown, fallback: string) {
  const response = (err as { response?: { status?: number; data?: unknown } } | null)?.response
  if (response?.status === 403) return '需要系统管理员权限才能访问或修改角色。'
  const body = response?.data
  function message(value: unknown): string {
    if (typeof value === 'string' && !value.trimStart().startsWith('<')) return value
    if (Array.isArray(value)) return value.map(message).filter(Boolean).join('；')
    if (value && typeof value === 'object') return Object.values(value).map(message).filter(Boolean).join('；')
    return ''
  }
  const data = body as { detail?: unknown; msg?: unknown; data?: unknown } | null
  return message(data?.detail) || message(data?.data) || message(data?.msg) || message(body) || fallback
}
function isForbidden(err: unknown) { return (err as { response?: { status?: number } } | null)?.response?.status === 403 }
function protectedHint(role: Role) {
  if (role.is_system) return '系统角色：只允许修改名称和备注，不可启停、调整菜单或删除。'
  return '本人角色：只允许修改名称和备注，不可启停、调整菜单或删除。'
}
function blockedDelete(role: Role) {
  if (role.is_system || role.is_current_user_role) return protectedHint(role)
  if (role.user_count > 0) return `该角色已绑定 ${role.user_count} 个账号，有关联的角色不可删除，可改为停用。`
  return ''
}

async function loadRoles() {
  listAbort?.abort()
  const task = new AbortController()
  listAbort = task
  loading.value = true
  forbidden.value = false
  error.value = ''
  try {
    const result = await request.get<unknown, Envelope<Page<Role>>>(endpoint, { signal: task.signal,
      params: { page: page.value, pageSize: pageSize.value, search: applied.value.search || undefined, is_active: applied.value.is_active || undefined } })
    if (task.signal.aborted) return
    if (!Array.isArray(result.data?.records)) throw new Error('Invalid roles page')
    rows.value = result.data.records
    total.value = result.data.total
  } catch (err) {
    if (!task.signal.aborted) {
      forbidden.value = isForbidden(err)
      if (forbidden.value) { rows.value = []; total.value = 0 }
      error.value = parseError(err, '角色列表加载失败，请重试。')
    }
  } finally { if (!task.signal.aborted) loading.value = false }
}
function searchRoles() { applied.value = { ...query, search: query.search.trim() }; page.value = 1; void loadRoles() }
function resetRoles() { Object.assign(query, { search: '', is_active: '' }); searchRoles() }
function goPage(value: number) { page.value = value; void loadRoles() }
function changeSize(value: number) { pageSize.value = value; page.value = 1; void loadRoles() }
onMounted(loadRoles)
onBeforeUnmount(() => { listAbort?.abort(); editorAbort?.abort() })

async function openEditor(role: Role | null = null) {
  editorAbort?.abort()
  const task = new AbortController()
  editorAbort = task
  Object.assign(editor, { visible: true, role, loading: true, ready: false, saving: false, error: '', term: '' })
  Object.assign(form, blankForm())
  tree.value = []
  showMenus.value = false
  try {
    const updated = role ? unwrapDetail<Role>(await request.get<unknown, Role>(`${endpoint}${role.id}/`, { signal: task.signal })) : null
    if (task.signal.aborted) return
    if (updated) {
      editor.role = updated
      const { code, name, remark, is_active } = updated
      Object.assign(form, { code, name, remark, is_active, menu_ids: [...(updated.menu_ids ?? [])] })
    }
    const menuResult = await request.get<unknown, Envelope<MenuNode[]>>(`${endpoint}menu-tree/`, { signal: task.signal })
    if (task.signal.aborted) return
    if (!Array.isArray(menuResult.data)) throw new Error('Invalid menu tree')
    tree.value = menuResult.data
    editor.ready = true
    showMenus.value = true
  } catch (err) { if (!task.signal.aborted) editor.error = parseError(err, '角色或菜单资源加载失败，请重试。') }
  finally { if (!task.signal.aborted) editor.loading = false }
}
function matchMenu(value: string, node: MenuNode) {
  const term = value.trim().toLowerCase()
  return !term || [node.name, node.code, node.path].some((field) => field.toLowerCase().includes(term))
}
function checkMenus(node: MenuNode, { checkedKeys }: { checkedKeys: number[] }) {
  const keys = new Set(checkedKeys)
  if (!keys.has(node.id)) {
    // 取消上级时同步取消下级，避免保存时后端重新补回上级。
    function drop(nodes: MenuNode[]) { for (const child of nodes) { keys.delete(child.id); drop(child.children ?? []) } }
    drop(node.children ?? [])
  } else {
    const added = new Set<number>()
    let parent: number | null | undefined = node.parent
    while (parent != null && menuIndex.value.has(parent) && !added.has(parent)) {
      added.add(parent)
      keys.add(parent)
      parent = menuIndex.value.get(parent)?.parent
    }
  }
  form.menu_ids = [...keys]
  treeView.value?.setCheckedKeys(form.menu_ids)
}
async function saveRole() {
  if (!editor.ready || editor.saving) return
  editor.error = ''
  const name = form.name.trim(), code = form.code.trim()
  if (!name || (!isProtected.value && !code)) { editor.error = '请填写角色名称和角色编码。'; return }
  editor.saving = true
  const fields = { name, remark: form.remark.trim(), ...(isProtected.value ? {} : { code, is_active: form.is_active, menu_ids: form.menu_ids }) }
  try {
    if (editor.role) await request.patch(`${endpoint}${editor.role.id}/`, fields)
    else await request.post(endpoint, fields)
    ElMessage.success('角色已保存。')
    editor.visible = false
    if (!editor.role) page.value = 1
    await loadRoles()
  } catch (err) { editor.error = parseError(err, '角色保存失败，输入内容已保留。') }
  finally { editor.saving = false }
}
async function confirmAction(text: string, title: string, action: string) {
  try {
    await ElMessageBox.confirm(text, title, { type: 'warning', confirmButtonText: action, cancelButtonText: '取消' })
    return true
  } catch { return false }
}
async function toggleRole(role: Role) {
  if (operation.value || role.is_system || role.is_current_user_role) return
  const action = role.is_active ? '停用' : '启用'
  if (!await confirmAction(role.is_active ? `停用「${role.name}」后，该角色不再向绑定账号授予菜单权限。` : `确认启用「${role.name}」？`, `${action}角色`, action) || operation.value) return
  operation.value = true
  try { await request.patch(`${endpoint}${role.id}/`, { is_active: !role.is_active }); ElMessage.success(`角色已${action}。`); await loadRoles() }
  catch (err) { ElMessage.error(parseError(err, `${action}角色失败，请重试。`)) }
  finally { operation.value = false }
}
async function deleteRole(role: Role) {
  if (operation.value || blockedDelete(role)) return
  if (!await confirmAction(`确认删除尚未绑定账号的角色「${role.name}」？此操作不可撤销。`, '删除角色', '确认删除') || operation.value) return
  operation.value = true
  try {
    await request.delete(`${endpoint}${role.id}/`)
    ElMessage.success('角色已删除。')
    if (rows.value.length === 1 && page.value > 1) page.value--
    await loadRoles()
  } catch (err) { ElMessage.error(parseError(err, '角色删除失败，请重试。')) }
  finally { operation.value = false }
}

</script>

<template>
  <div class="qms-page role-page">
    <header class="role-title"><h1>角色管理</h1><p>管理角色的菜单和操作权限；账号的角色在用户管理中分配。</p></header>
    <el-form class="role-filters" inline aria-label="角色筛选" @submit.prevent="searchRoles">
      <el-form-item label="名称或编码">
        <el-input v-model="query.search" aria-label="名称或编码" placeholder="搜索角色名称 / 编码" clearable :disabled="forbidden" />
      </el-form-item>
      <el-form-item label="启用状态">
        <el-select v-model="query.is_active" class="status-filter" aria-label="启用状态" placeholder="全部状态" :disabled="forbidden" clearable>
          <el-option label="启用" value="true" /><el-option label="停用" value="false" />
        </el-select>
      </el-form-item>
      <el-form-item><el-button type="primary" native-type="submit" :loading="loading" :disabled="forbidden">查询</el-button><el-button :disabled="forbidden" @click="resetRoles">重置</el-button></el-form-item>
      <el-form-item class="create-role"><TableColumnSettings :settings="columnSettings" /><el-button type="primary" :disabled="forbidden || loading" @click="openEditor()">新建角色</el-button></el-form-item>
    </el-form>
    <div v-if="error" class="roles-feedback" role="alert">{{ error }} <el-button v-if="!forbidden" link type="primary" @click="loadRoles">重试</el-button></div>
    <div class="qms-page__body roles-table">
      <el-table v-loading="loading" :data="rows" row-key="id" stripe height="100%" class="qms-table">
        <el-table-column v-for="column in visibleColumns" :key="column.key" :prop="column.key" :label="column.label" :min-width="column.minWidth" show-overflow-tooltip>
          <template #default="{ row }">
            <template v-if="column.key === 'name'"><span>{{ row.name }}</span><el-tag v-if="row.is_system" class="role-marker" size="small" type="warning">系统</el-tag><el-tag v-if="row.is_current_user_role" class="role-marker" size="small" type="info">本人</el-tag></template>
            <el-tag v-else-if="column.key === 'is_active'" size="small" :type="row.is_active ? 'success' : 'info'">{{ row.is_active ? '启用' : '停用' }}</el-tag>
            <span v-else-if="column.key === 'menu_count'" :title="row.menu_codes?.join('、')">{{ row.menu_codes?.length ?? row.menu_ids?.length ?? 0 }} 项菜单/操作</span>
            <template v-else-if="column.key === 'user_count'">{{ row.user_count ?? 0 }} 个</template>
            <template v-else>{{ row[column.key] ?? '—' }}</template>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="178">
          <template #default="{ row }">
            <el-button link type="primary" :disabled="operation" @click="openEditor(row)">编辑</el-button>
            <el-button v-if="!row.is_system && !row.is_current_user_role" link :type="row.is_active ? 'warning' : 'primary'" :disabled="operation" @click="toggleRole(row)">{{ row.is_active ? '停用' : '启用' }}</el-button>
            <el-button v-if="!blockedDelete(row)" link type="danger" :disabled="operation" @click="deleteRole(row)">删除</el-button>
            <span v-else-if="row.is_system || row.is_current_user_role" class="role-restriction" :title="blockedDelete(row)">受保护</span>
            <span v-else class="role-restriction" :title="blockedDelete(row)">已绑定</span>
          </template>
        </el-table-column>
        <template #empty><span v-if="!loading && !error">没有符合筛选条件的角色。</span></template>
      </el-table>
    </div>
    <footer class="qms-pager roles-pager">
      <el-pagination :current-page="page" :page-size="pageSize" :total="total" :page-sizes="[10, 20, 30, 50]" :disabled="loading || forbidden"
        layout="total, sizes, prev, pager, next" :pager-count="5" @update:current-page="goPage" @update:page-size="changeSize" />
    </footer>

    <el-dialog v-model="editor.visible" :title="editor.role ? `编辑角色 · ${editor.role.name}` : '新建角色'" width="min(700px, calc(100vw - 24px))"
      :close-on-click-modal="false" :close-on-press-escape="!editor.saving" :show-close="!editor.saving" destroy-on-close @close="editorAbort?.abort()">
      <div v-loading="editor.loading" class="role-editor">
        <el-alert v-if="editor.error" :title="editor.error" type="error" show-icon :closable="false" class="editor-alert" />
        <el-button v-if="!editor.ready && !editor.loading" link type="primary" @click="openEditor(editor.role)">重试</el-button>
        <el-form v-if="editor.ready" id="role-editor-form" :model="form" label-width="86px" :disabled="editor.saving" @submit.prevent="saveRole">
          <el-alert v-if="editor.role && isProtected" :title="protectedHint(editor.role)" type="info" show-icon :closable="false" class="editor-alert" />
          <div class="role-fields">
            <el-form-item required label="角色编码"><el-input v-model="form.code" :disabled="isProtected" aria-label="角色编码" maxlength="32" autocomplete="off" placeholder="例如 IQC_REVIEWER" /></el-form-item>
            <el-form-item required label="角色名称"><el-input v-model="form.name" aria-label="角色名称" maxlength="64" autocomplete="off" /></el-form-item>
          </div>
          <el-form-item label="启用状态"><el-switch v-model="form.is_active" :disabled="isProtected" aria-label="角色启用状态" active-text="启用" inactive-text="停用" /></el-form-item>
          <el-form-item label="备注"><el-input v-model="form.remark" aria-label="备注" maxlength="255" show-word-limit type="textarea" :rows="2" /></el-form-item>
          <section class="menu-permissions" aria-labelledby="roles-menu-heading">
            <div class="menu-heading"><h2 id="roles-menu-heading">菜单权限</h2><span>已选 {{ form.menu_ids.length }} 项</span></div>
            <p>{{ isProtected ? '该角色的菜单权限仅供查看。' : '勾选子资源会同时选择上级；取消上级会清除下级。' }}</p>
            <el-input v-model="editor.term" aria-label="搜索菜单权限" placeholder="按菜单名称、权限编码或路由筛选" clearable @input="treeView?.filter(editor.term)" />
            <el-tree v-if="showMenus" ref="treeView" :data="tree" node-key="id" :props="{ label: 'name', children: 'children', disabled: () => isProtected || editor.saving }"
              :default-checked-keys="form.menu_ids" :filter-node-method="matchMenu" check-strictly show-checkbox default-expand-all
              class="role-menu-tree" empty-text="没有可查询的菜单资源。" @check="checkMenus">
              <template #default="{ data }"><span class="tree-label"><span>{{ data.name }}</span><el-tag v-if="data.menu_type === 'BUTTON'" size="small" type="info" effect="plain">操作</el-tag><small>{{ data.code }}</small></span></template>
            </el-tree>
          </section>
        </el-form>
      </div>
      <template #footer><el-button :disabled="editor.saving" @click="editor.visible = false">取消</el-button><el-button form="role-editor-form" type="primary" native-type="submit" :loading="editor.saving" :disabled="!editor.ready">保存角色</el-button></template>
    </el-dialog>

  </div>
</template>

<style scoped>
.role-title { padding: 16px 20px 10px; }
.role-title h1 { margin: 0; font-size: 17px; font-weight: 600; }
.role-title p, .menu-permissions p { margin: 6px 0 0; color: var(--el-text-color-secondary); font-size: 13px; }
.role-filters { display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: center; padding: 10px 20px 14px; border-bottom: 1px solid var(--el-border-color-lighter); }
.role-filters :deep(.el-form-item) { margin: 0; }
.status-filter { width: 112px; }
.create-role { margin-inline-start: auto !important; }
.roles-table { min-height: 160px; }
.roles-feedback { padding: 8px 20px; color: var(--el-color-danger); font-size: 13px; }
.role-marker { margin-inline-start: 6px; }
.role-restriction { margin-inline-start: 8px; color: var(--el-text-color-secondary); font-size: 12px; }
.roles-pager { flex-shrink: 0; }
.role-editor { min-height: 56px; }
.editor-alert { margin-bottom: 12px; }
.role-fields { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
.menu-permissions { padding: 12px; border: 1px solid var(--el-border-color-lighter); border-radius: 4px; }
.menu-heading { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; }
.menu-heading h2 { margin: 0; font-size: 14px; }
.menu-heading span { color: var(--el-text-color-secondary); font-size: 13px; }
.menu-permissions p { margin-block: 4px 10px; }
.role-menu-tree { margin-top: 8px; max-height: min(260px, 34vh); overflow: auto; }
.tree-label { display: inline-flex; align-items: center; gap: 8px; }
.tree-label small { color: var(--el-text-color-secondary); }
@media (max-width: 680px) { .role-fields { grid-template-columns: minmax(0, 1fr); } }
</style>
