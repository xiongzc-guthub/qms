<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import request, { unwrapDetail } from '@/api/request'
import TableColumnSettings from '@/components/TableColumnSettings.vue'
import { useTableColumns } from '@/composables/useTableColumns'
import { useUserStore } from '@/stores/user'

const endpoint = '/users/'
interface Dept { id: number; name: string; code: string; parent: number | null; is_active: boolean }
interface DeptNode extends Dept { children: DeptNode[] }
interface Person { id: number; name: string; code: string; dept: number | null; dept_name: string }
interface RoleOption { id: number; name: string; code: string; is_active: boolean }
interface Assignment extends RoleOption { enabled: boolean; effective: boolean }
interface Account {
  id: number; username: string; name: string; personnel: number | null; personnel_code: string; dept: number | null;
  dept_name: string; is_active: boolean; is_superuser: boolean; is_protected?: boolean; must_change_password: boolean; roles: Assignment[];
}
interface Permission { id: number; name: string; code: string; menu_type: string; children: Permission[] }
interface Envelope<T> { code: number; data: T }
interface Page<T> { records: T[]; total: number }
interface TreeHandle { filter: (value: string) => void }

const me = useUserStore()
const depts = ref<Dept[]>([])
const deptLoading = ref(false)
const deptError = ref('')
const deptTree = ref<TreeHandle>()
const deptTerm = ref('')
const department = ref<number | null>(null)
const accounts = ref<Account[]>([])
const query = reactive({ keyword: '', status: '' })
const applied = ref({ ...query })
const page = ref(1), size = ref(20), total = ref(0)
const columnSettings = useTableColumns({
  accountKey: () => me.user?.id, pageKey: 'sys-users',
  columns: [
    { key: 'name', label: '姓名', minWidth: 100 },
    { key: 'username', label: '登录账号', minWidth: 142 },
    { key: 'dept_name', label: '部门', minWidth: 134 },
    { key: 'personnel_code', label: '人员编号', minWidth: 120 },
    { key: 'is_active', label: '账号状态', minWidth: 145 },
  ],
})
const visibleColumns = columnSettings.visibleColumns
const listLoading = ref(false), listError = ref(''), forbidden = ref(false)
const selected = ref<Account | null>(null), selectionId = ref<number | null>(null)
const detailLoading = ref(false), detailError = ref('')
const activeRole = ref<number | null>(null), roleSearch = ref('')
const permissions = ref<Permission[]>([])
const permissionsLoading = ref(false), permissionsError = ref('')
const pendingAction = ref(false)
const editor = reactive({ visible: false, account: null as Account | null, username: '', isActive: true, person: null as number | null, saving: false, error: '' })
const people = reactive({ records: [] as Person[], loading: false, error: '', term: '', page: 1, total: 0, boundOption: null as Person | null })
const assignment = reactive({ visible: false, account: null as Account | null, role: null as number | null, options: [] as RoleOption[], loading: false, saving: false, error: '' })
const controllers = new Map<string, AbortController>()

function nextRequest(key: string) {
  controllers.get(key)?.abort()
  const task = new AbortController()
  controllers.set(key, task)
  return task
}
function abort(key: string) { controllers.get(key)?.abort() }
onBeforeUnmount(() => controllers.forEach((task) => task.abort()))
const deptNodes = computed(() => {
  const index = new Map(depts.value.map((entry) => [entry.id, { ...entry, children: [] } as DeptNode]))
  const roots: DeptNode[] = []
  for (const node of index.values()) {
    const parent = node.parent == null ? undefined : index.get(node.parent)
    const visited = new Set([node.id]); let cursor = parent
    while (cursor && !visited.has(cursor.id)) { visited.add(cursor.id); cursor = cursor.parent == null ? undefined : index.get(cursor.parent) }
    if (parent && !cursor) parent.children.push(node)
    else roots.push(node)
  }
  return roots
})
const visibleRoles = computed(() => {
  const term = roleSearch.value.trim().toLowerCase()
  return (selected.value?.roles ?? []).filter((role) => role.name.toLowerCase().includes(term) || role.code.toLowerCase().includes(term))
})
const rolePreview = computed(() => selected.value?.roles.find((role) => role.id === activeRole.value))
const peopleOptions = computed(() => people.boundOption && !people.records.some((row) => row.id === people.boundOption?.id)
  ? [people.boundOption, ...people.records] : people.records)

function protectedAccount(account: Account | null) { return !!account && (account.is_protected || account.is_superuser || account.id === me.user?.id) }
function protection(account: Account) {
  if (account.id === me.user?.id) return '当前登录账号不可在此更名、启停、重置密码或调整角色。'
  return '超级管理员账号不可在此更名、启停、重置密码或调整角色。'
}
function formatError(error: unknown, fallback: string) {
  const response = (error as { response?: { status?: number; data?: unknown } } | null)?.response
  if (response?.status === 403) return '需要系统管理员权限，或该账号不允许此操作。'
  function message(value: unknown): string {
    if (typeof value === 'string') return value.trimStart().startsWith('<') ? '' : value
    if (Array.isArray(value)) return value.map(message).filter(Boolean).join('；')
    if (value && typeof value === 'object') return Object.values(value).map(message).filter(Boolean).join('；')
    return ''
  }
  const data = response?.data as { detail?: string; msg?: string; data?: unknown } | undefined
  return message(data?.detail) || message(data?.data) || message(data?.msg) || message(data) || fallback
}
function matchDept(term: string, row: DeptNode) { return `${row.name} ${row.code}`.toLowerCase().includes(term.trim().toLowerCase()) }
async function loadDepartments() {
  const task = nextRequest('departments')
  deptLoading.value = true; deptError.value = ''
  try {
    const result = unwrapDetail<Dept[]>(await request.get<unknown, Dept[]>(`${endpoint}departments/`, { signal: task.signal }))
    if (!task.signal.aborted) { if (!Array.isArray(result)) throw Error('Invalid departments'); depts.value = result }
  } catch (error) { if (!task.signal.aborted) deptError.value = formatError(error, '部门加载失败。') }
  finally { if (!task.signal.aborted) deptLoading.value = false }
}
function resetSelection() {
  abort('detail'); abort('permissions')
  selectionId.value = null; selected.value = null; activeRole.value = null; permissions.value = []
  detailError.value = ''; detailLoading.value = false; permissionsError.value = ''; permissionsLoading.value = false
}
async function loadAccounts() {
  const task = nextRequest('accounts')
  listLoading.value = true; listError.value = ''; forbidden.value = false
  try {
    const result = await request.get<unknown, Envelope<Page<Account>>>(endpoint, { signal: task.signal, params: {
      page: page.value, pageSize: size.value, dept: department.value ?? undefined, search: applied.value.keyword || undefined, is_active: applied.value.status || undefined,
    } })
    if (task.signal.aborted) return
    if (!Array.isArray(result.data?.records)) throw Error('Invalid accounts')
    accounts.value = result.data.records; total.value = result.data.total
    if (selectionId.value !== null && !accounts.value.some((account) => account.id === selectionId.value)) resetSelection()
  } catch (error) {
    if (!task.signal.aborted) {
      forbidden.value = (error as { response?: { status?: number } } | null)?.response?.status === 403
      if (forbidden.value) { accounts.value = []; total.value = 0; resetSelection() }
      listError.value = formatError(error, '用户列表加载失败。')
    }
  } finally { if (!task.signal.aborted) listLoading.value = false }
}
function search() { applied.value = { keyword: query.keyword.trim(), status: query.status }; page.value = 1; void loadAccounts() }
function clearSearch() { Object.assign(query, { keyword: '', status: '' }); search() }
function selectDept(id: number | null) {
  if (id === department.value) return
  department.value = id; resetSelection(); search()
}
function goPage(value: number) { page.value = value; resetSelection(); void loadAccounts() }
function changeSize(value: number) { size.value = value; goPage(1) }
onMounted(() => { void loadDepartments(); void loadAccounts() })

async function loadAccount(id: number) {
  const task = nextRequest('detail')
  detailLoading.value = true; detailError.value = ''
  try {
    const result = unwrapDetail<Account>(await request.get<unknown, Account>(`${endpoint}${id}/`, { signal: task.signal }))
    if (task.signal.aborted) return
    selected.value = result
    if (activeRole.value !== null && !result.roles.some((role) => role.id === activeRole.value)) { activeRole.value = null; permissions.value = [] }
  } catch (error) { if (!task.signal.aborted) detailError.value = formatError(error, '账号详情加载失败。') }
  finally { if (!task.signal.aborted) detailLoading.value = false }
}
function accountRow({ row }: { row: Account }) { return row.id === selectionId.value ? 'selected-row' : '' }
function assignmentRow({ row }: { row: Assignment }) { return row.id === activeRole.value ? 'selected-row' : '' }
function selectAccount(account: Account) {
  if (selectionId.value === account.id && !detailError.value) return
  resetSelection(); selectionId.value = account.id; roleSearch.value = ''; void loadAccount(account.id)
}
async function selectRole(role: Assignment) {
  if (!selected.value) return
  const task = nextRequest('permissions')
  activeRole.value = role.id; permissions.value = []; permissionsError.value = ''; permissionsLoading.value = true
  try {
    const result = await request.get<unknown, Envelope<Permission[]>>(`${endpoint}${selected.value.id}/roles/${role.id}/permission-tree/`, { signal: task.signal })
    if (!task.signal.aborted) { if (!Array.isArray(result.data)) throw Error('Invalid permissions'); permissions.value = result.data }
  } catch (error) { if (!task.signal.aborted) permissionsError.value = formatError(error, '权限树加载失败。') }
  finally { if (!task.signal.aborted) permissionsLoading.value = false }
}
async function loadPeople(term: string, pageNo = 1) {
  if (!editor.visible || editor.account) return
  const task = nextRequest('people')
  people.term = term; people.loading = true; people.error = ''; people.page = pageNo
  try {
    const result = await request.get<unknown, Envelope<Page<Person>>>(`${endpoint}personnel-options/`, { signal: task.signal,
      params: { search: term.trim() || undefined, dept: department.value ?? undefined, page: pageNo, pageSize: 20 } })
    if (!task.signal.aborted) { people.records = pageNo === 1 ? result.data.records : [...people.records, ...result.data.records]; people.total = result.data.total }
  } catch (error) { if (!task.signal.aborted) people.error = formatError(error, '人员候选加载失败。') }
  finally { if (!task.signal.aborted) people.loading = false }
}
function openEditor(account: Account | null = null) {
  if (forbidden.value || protectedAccount(account)) return
  Object.assign(editor, { visible: true, account, username: account?.username ?? '', isActive: account?.is_active ?? true, person: null, error: '', saving: false })
  Object.assign(people, { records: [], total: 0, term: '', error: '', boundOption: null })
  if (!account) void loadPeople('')
}
async function saveUser() {
  if (editor.saving || protectedAccount(editor.account)) return
  const username = editor.username.trim()
  if (!username || (!editor.account && editor.person === null)) { editor.error = editor.account ? '请填写登录账号。' : '请选择人员档案并填写登录账号。'; return }
  if (!/^[\p{L}\p{N}_@.+-]+$/u.test(username)) { editor.error = '登录账号只允许字母、数字和 @ . + - _。'; return }
  editor.saving = true; editor.error = ''
  try {
    if (editor.account) await request.patch(`${endpoint}${editor.account.id}/`, { username, is_active: editor.isActive })
    else await request.post(endpoint, { personnel: editor.person, username })
    ElMessage.success(editor.account ? '账号已保存。' : '账号已创建。请按部署约定线下通知初始口令，用户首次登录时须修改密码。')
    const changedId = editor.account?.id
    editor.visible = false
    if (!changedId) page.value = 1
    await loadAccounts()
    if (changedId && selectionId.value === changedId) await loadAccount(changedId)
  } catch (error) { editor.error = formatError(error, '账号保存失败，请重试。') }
  finally { editor.saving = false }
}
async function resetPassword(account: Account) {
  if (pendingAction.value || protectedAccount(account) || !account.is_active) return
  try { await ElMessageBox.confirm(`重置「${account.username}」的密码后，该账号下次登录必须修改密码。确认继续？`, '重置密码', { type: 'warning', confirmButtonText: '确认重置', cancelButtonText: '取消' }) }
  catch { return }
  if (pendingAction.value) return
  pendingAction.value = true
  try {
    await request.post(`${endpoint}${account.id}/reset-password/`, {})
    ElMessage.success('密码已重置。请按部署约定线下通知临时口令，用户下次登录时须修改。')
    await loadAccounts()
    if (selectionId.value === account.id) await loadAccount(account.id)
  } catch (error) { ElMessage.error(formatError(error, '重置密码失败。')) }
  finally { pendingAction.value = false }
}
async function openAssignment() {
  if (!selected.value || protectedAccount(selected.value) || !selected.value.is_active) return
  const task = nextRequest('role-options')
  Object.assign(assignment, { visible: true, account: selected.value, role: null, options: [], loading: true, saving: false, error: '' })
  try {
    const result = unwrapDetail<RoleOption[]>(await request.get<unknown, RoleOption[]>(`${endpoint}${selected.value.id}/role-options/`, { signal: task.signal }))
    if (!task.signal.aborted) assignment.options = result
  } catch (error) { if (!task.signal.aborted) assignment.error = formatError(error, '可选角色加载失败。') }
  finally { if (!task.signal.aborted) assignment.loading = false }
}
async function addRole() {
  if (!assignment.account || assignment.role === null || assignment.saving || protectedAccount(assignment.account)) return
  const id = assignment.account.id
  assignment.saving = true; assignment.error = ''
  try {
    await request.post(`${endpoint}${id}/roles/`, { role: assignment.role })
    assignment.visible = false
    if (selectionId.value === id) await loadAccount(id)
    ElMessage.success('已添加角色，账号与该角色的关联默认启用。')
  } catch (error) { assignment.error = formatError(error, '角色添加失败。') }
  finally { assignment.saving = false }
}
async function toggleRole(role: Assignment, value: boolean) {
  if (!selected.value || protectedAccount(selected.value) || pendingAction.value || (value && (!role.is_active || !selected.value.is_active))) return
  const id = selected.value.id
  pendingAction.value = true
  try {
    await request.patch(`${endpoint}${id}/roles/${role.id}/`, { enabled: value })
    if (selectionId.value === id) await loadAccount(id)
    ElMessage.success(value ? '账号的角色关联已启用。' : '账号的角色关联已停用。')
  } catch (error) { ElMessage.error(formatError(error, '修改角色关联失败。')) }
  finally { pendingAction.value = false }
}
</script>

<template>
  <div class="user-workspace" aria-label="用户管理工作台">
    <aside class="user-panel departments" aria-labelledby="departments-heading">
      <h2 id="departments-heading">行政组织</h2>
      <el-input v-model="deptTerm" aria-label="搜索部门" placeholder="搜索部门" clearable @input="deptTree?.filter(deptTerm)" />
      <button type="button" class="all-depts" :aria-pressed="department === null" @click="selectDept(null)">全部部门</button>
      <el-tree v-loading="deptLoading" ref="deptTree" :data="deptNodes" node-key="id" :props="{ label: 'name' }" :current-node-key="department ?? undefined"
        default-expand-all highlight-current :expand-on-click-node="false" :filter-node-method="matchDept" empty-text="没有可显示的部门" @node-click="(row: DeptNode) => selectDept(row.id)">
        <template #default="{ data }"><span>{{ data.name }}</span><small v-if="!data.is_active" class="muted dept-flag">停用</small></template>
      </el-tree>
      <p v-if="deptError" class="panel-error" role="alert">{{ deptError }} <el-button link type="primary" @click="loadDepartments">重试</el-button></p>
    </aside>

    <div class="user-main">
      <section class="user-panel account-panel" aria-labelledby="users-heading">
        <div class="panel-head"><h2 id="users-heading">用户账号</h2><div class="panel-actions"><TableColumnSettings :settings="columnSettings"/><el-button type="primary" :disabled="forbidden || listLoading" @click="openEditor()">新增用户</el-button></div></div>
        <el-form class="account-filters" inline aria-label="用户筛选" @submit.prevent="search">
          <el-form-item label="关键词"><el-input v-model="query.keyword" aria-label="用户关键词" placeholder="姓名 / 登录账号 / 人员编号" clearable /></el-form-item>
          <el-form-item label="账号状态"><el-select v-model="query.status" class="status-filter" aria-label="账号状态" placeholder="全部" clearable><el-option label="启用" value="true" /><el-option label="停用" value="false" /></el-select></el-form-item>
          <el-form-item><el-button type="primary" native-type="submit" :loading="listLoading" :disabled="forbidden">查询</el-button><el-button :disabled="forbidden" @click="clearSearch">重置</el-button></el-form-item>
        </el-form>
        <p v-if="listError" class="panel-error" role="alert">{{ listError }} <el-button v-if="!forbidden" link type="primary" @click="loadAccounts">重试</el-button></p>
        <div class="account-table">
          <el-table v-loading="listLoading" :data="accounts" row-key="id" stripe height="100%" class="qms-table"
            :row-class-name="accountRow" @row-click="selectAccount">
            <el-table-column type="index" label="序号" width="60" :index="(i: number) => (page - 1) * size + 1 + i" />
            <el-table-column v-for="column in visibleColumns" :key="column.key" :prop="column.key" :label="column.label" :min-width="column.minWidth" show-overflow-tooltip>
              <template #default="{ row }">
                <el-button v-if="column.key === 'username'" link type="primary" :aria-current="row.id === selectionId ? 'true' : undefined" @click.stop="selectAccount(row)">{{ row.username }}</el-button>
                <span v-else-if="column.key === 'is_active'"><el-tag :type="row.is_active ? 'success' : 'info'" size="small">{{ row.is_active ? '启用' : '停用' }}</el-tag><el-tag v-if="row.must_change_password" type="warning" size="small" class="password-tag">待改密</el-tag></span>
                <template v-else>{{ row[column.key] ?? '—' }}</template>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="178"><template #default="{ row }">
              <span v-if="protectedAccount(row)" :title="protection(row)" class="muted">{{ row.id === me.user?.id ? '本人账号 · 受保护' : '超级管理员 · 受保护' }}</span>
              <template v-else><el-button link type="primary" :disabled="pendingAction" @click.stop="openEditor(row)">编辑</el-button><el-button link type="warning" :disabled="pendingAction || !row.is_active" :title="row.is_active ? undefined : '停用账号不能重置密码'" @click.stop="resetPassword(row)">重置密码</el-button></template>
            </template></el-table-column>
            <template #empty><span v-if="!listLoading && !listError">没有符合条件的账号。</span></template>
          </el-table>
        </div>
        <footer class="pager"><el-pagination small :current-page="page" :page-size="size" :total="total" :page-sizes="[10, 20, 30, 50]" :pager-count="5"
          :disabled="forbidden || listLoading" layout="total, sizes, prev, pager, next" @update:current-page="goPage" @update:page-size="changeSize" /></footer>
      </section>

      <div class="relationship-panels">
        <section class="user-panel roles-panel" aria-labelledby="user-roles-heading" v-loading="detailLoading">
          <div class="panel-head"><h2 id="user-roles-heading">用户角色关系 <span v-if="selected">· {{ selected.name || selected.username }}</span></h2>
            <el-button v-if="selected" :disabled="protectedAccount(selected) || !selected.is_active || pendingAction || detailLoading" type="primary" plain @click="openAssignment">新增角色</el-button>
          </div>
          <p v-if="detailError" class="panel-error" role="alert">{{ detailError }} <el-button v-if="selectionId" link type="primary" @click="loadAccount(selectionId)">重试</el-button></p>
          <p v-else-if="!selected && !detailLoading" class="empty-hint">请选择一条用户记录。</p>
          <template v-if="selected">
            <p v-if="protectedAccount(selected)" class="panel-note muted">{{ protection(selected) }}</p>
            <p v-else-if="!selected.is_active" class="panel-note muted">账号已停用，不能新增或启用角色关联。</p>
            <el-input v-model="roleSearch" aria-label="查找用户角色" placeholder="查找角色名称 / 编码" clearable class="role-filter" />
            <div class="relationship-table"><el-table :data="visibleRoles" row-key="id" stripe class="qms-table" height="100%"
              :row-class-name="assignmentRow" @row-click="selectRole">
              <el-table-column prop="code" label="角色编码" min-width="113" show-overflow-tooltip />
              <el-table-column label="角色名称" min-width="122"><template #default="{ row }"><el-button link type="primary" :aria-current="row.id === activeRole ? 'true' : undefined" @click.stop="selectRole(row)">{{ row.name }}</el-button></template></el-table-column>
              <el-table-column label="关联启用" width="94"><template #default="{ row }"><el-switch :model-value="row.enabled" :disabled="protectedAccount(selected) || pendingAction || (!row.enabled && (!row.is_active || !selected?.is_active))" :title="!row.enabled && !row.is_active ? '角色全局停用，不能启用关联' : undefined" :aria-label="`启用 ${row.name} 的账号关联`" @click.stop @update:model-value="(value: string | number | boolean) => toggleRole(row, value === true)" /></template></el-table-column>
              <el-table-column label="角色状态" width="101"><template #default="{ row }"><el-tag :type="row.is_active ? 'success' : 'info'" size="small">{{ row.is_active ? '全局启用' : '全局停用' }}</el-tag></template></el-table-column>
              <template #empty>没有符合条件的角色关联。</template>
            </el-table></div>
          </template>
        </section>
        <section class="user-panel permissions-panel" aria-labelledby="role-permissions-heading" v-loading="permissionsLoading">
          <div class="panel-head"><h2 id="role-permissions-heading">WEB 功能权限 <span v-if="rolePreview">· {{ rolePreview.name }}</span></h2><el-tag effect="plain" type="info" size="small">只读</el-tag></div>
          <p v-if="rolePreview && !rolePreview.effective" class="panel-note muted">{{ !rolePreview.is_active ? '该角色已全局停用，当前不会授予权限。' : !rolePreview.enabled ? '此账号的角色关联已停用，当前不会授予权限。' : '当前账号未从该角色获得有效权限。' }}</p>
          <p v-if="permissionsError" role="alert" class="panel-error">{{ permissionsError }} <el-button v-if="rolePreview" link type="primary" @click="selectRole(rolePreview)">重试</el-button></p>
          <p v-else-if="!rolePreview" class="empty-hint">点击左侧角色查看权限资源。</p>
          <div v-else class="permissions-tree">
            <el-tree :data="permissions" node-key="id" :props="{ label: 'name' }" default-expand-all empty-text="该角色没有可显示的 WEB 功能权限。">
              <template #default="{ data }"><span>{{ data.name }}</span><small class="muted dept-flag">{{ data.code }}</small></template>
            </el-tree>
          </div>
        </section>
      </div>
    </div>

    <el-dialog v-model="editor.visible" :title="editor.account ? '编辑用户' : '新增用户'" width="min(540px, calc(100vw - 24px))" destroy-on-close
      :close-on-click-modal="false" :close-on-press-escape="!editor.saving" :show-close="!editor.saving" @close="abort('people')">
      <el-alert v-if="editor.error" type="error" :title="editor.error" :closable="false" show-icon class="dialog-alert" />
      <el-form id="user-editor-form" label-width="94px" :disabled="editor.saving" @submit.prevent="saveUser">
        <el-form-item v-if="!editor.account" required label="人员档案">
          <el-select v-model="editor.person" aria-label="人员档案" filterable remote clearable :remote-method="(term: string) => loadPeople(term)" :loading="people.loading" placeholder="搜索已启用、未绑定的人员档案"
            @change="(id: number) => people.boundOption = people.records.find((item) => item.id === id) ?? null">
            <el-option v-for="person in peopleOptions" :key="person.id" :value="person.id" :label="`${person.name} · ${person.code}${person.dept_name ? ` · ${person.dept_name}` : ''}`" />
            <template v-if="people.records.length < people.total" #footer><el-button link type="primary" :loading="people.loading" @click="loadPeople(people.term, people.page + 1)">加载更多</el-button></template>
          </el-select>
          <small v-if="people.error" class="panel-error" role="alert">{{ people.error }} <el-button link type="primary" @click="loadPeople(people.term)">重试</el-button></small>
        </el-form-item>
        <el-form-item v-else label="姓名"><span>{{ editor.account.name || '—' }}</span></el-form-item>
        <el-form-item required label="登录账号"><el-input v-model="editor.username" aria-label="登录账号" maxlength="150" autocomplete="off" placeholder="手动填写登录账号" /></el-form-item>
        <el-form-item v-if="editor.account" label="账号启用"><el-switch v-model="editor.isActive" aria-label="账号启用" /></el-form-item>
        <p v-else class="muted">初始口令不会在页面显示，请按部署约定线下通知。首次登录必须修改密码。</p>
      </el-form>
      <template #footer><el-button :disabled="editor.saving" @click="editor.visible = false">取消</el-button><el-button type="primary" form="user-editor-form" native-type="submit" :loading="editor.saving">保存账号</el-button></template>
    </el-dialog>

    <el-dialog v-model="assignment.visible" :title="`新增角色 · ${assignment.account?.name || assignment.account?.username || ''}`" width="min(510px, calc(100vw - 24px))"
      destroy-on-close :close-on-click-modal="false" :close-on-press-escape="!assignment.saving" :show-close="!assignment.saving" @close="abort('role-options')">
      <el-alert v-if="assignment.error" type="error" :title="assignment.error" :closable="false" show-icon class="dialog-alert" />
      <el-form id="role-assignment-form" label-width="82px" :disabled="assignment.saving" @submit.prevent="addRole">
        <el-form-item required label="角色">
          <el-select v-model="assignment.role" :loading="assignment.loading" filterable aria-label="可选角色" placeholder="选择一个尚未关联的角色" no-data-text="没有可添加的角色">
            <el-option v-for="role in assignment.options" :key="role.id" :value="role.id" :label="`${role.name} · ${role.code}${role.is_active ? '' : '（全局停用）'}`" />
          </el-select>
        </el-form-item>
        <p class="muted">关联默认启用；如果角色已全局停用，该角色不会授予权限。</p>
      </el-form>
      <template #footer><el-button :disabled="assignment.saving" @click="assignment.visible = false">取消</el-button><el-button type="primary" form="role-assignment-form" native-type="submit" :disabled="assignment.role === null" :loading="assignment.saving">确认添加</el-button></template>
    </el-dialog>
  </div>
</template>

<style scoped>
.user-workspace { display: grid; grid-template-columns: clamp(174px, 17vw, 252px) minmax(0, 1fr); gap: 12px; box-sizing: border-box; min-height: 100%; padding: 12px; background: var(--el-fill-color-light); }
.user-panel { min-width: 0; border: 1px solid var(--el-border-color-lighter); border-radius: 5px; background: var(--el-bg-color); }
.departments { padding: 13px 10px; }
.departments h2, .panel-head h2 { margin: 0; font-size: 14px; font-weight: 600; }
.departments h2 { margin-bottom: 12px; }
.all-depts { display: block; width: 100%; padding: 8px; margin-block: 8px 3px; border: 0; border-radius: 4px; background: transparent; color: inherit; font: inherit; text-align: start; cursor: pointer; }
.all-depts:is(:hover, [aria-pressed='true']) { background: var(--el-color-primary-light-9); }
.departments :deep(.el-tree) { max-height: 65vh; overflow: auto; }
.dept-flag { margin-left: 6px; }
.user-main { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.panel-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; min-height: 34px; padding: 8px 12px; }
.panel-head h2 span, .muted { font-weight: 400; color: var(--el-text-color-secondary); font-size: 13px; }
.account-filters { display: flex; flex-wrap: wrap; padding: 4px 12px 10px; gap: 8px 14px; }
.account-filters :deep(.el-form-item) { margin: 0; }
.status-filter { width: 104px; }
.panel-actions { display: flex; align-items: center; gap: 8px; }
.account-table { height: clamp(170px, 25vh, 280px); }
.pager { display: flex; justify-content: flex-end; padding: 8px 12px; }
.password-tag { margin-left: 5px; }
.user-workspace :deep(.selected-row > td.el-table__cell) { background: var(--el-color-primary-light-9) !important; }
.user-workspace :deep(.qms-table .el-table__row) { cursor: pointer; }
.relationship-panels { display: grid; grid-template-columns: minmax(0, 5fr) minmax(0, 7fr); gap: 12px; flex: 1; }
.roles-panel, .permissions-panel { min-height: 270px; }
.role-filter { width: min(calc(100% - 24px), 285px); margin: 0 12px 8px; }
.relationship-table { height: clamp(175px, 26vh, 300px); }
.permissions-tree { max-height: 30vh; overflow: auto; padding: 4px 12px 12px; }
.panel-note, .panel-error, .empty-hint { padding: 0 12px; font-size: 13px; }
.panel-error { color: var(--el-color-danger); }
.empty-hint { color: var(--el-text-color-secondary); text-align: center; padding: 24px 12px; }
.dialog-alert { margin-bottom: 12px; }
@media (max-width: 1040px) { .relationship-panels { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 680px) { .user-workspace { grid-template-columns: minmax(0, 1fr); }.departments :deep(.el-tree) { max-height: 180px; } }
</style>
