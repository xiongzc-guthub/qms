<template>
  <div class="qms-page">
    <!-- 工具栏 -->
    <div class="qms-toolbar">
      <div class="qms-toolbar__left">
        <el-input
          v-model="query.keyword"
          placeholder="缺陷编码 / 名称 / 描述"
          clearable
          style="width: 210px"
          @keyup.enter="search"
          @clear="search"
        />
        <el-select
          v-model="query.severity"
          placeholder="严重程度"
          clearable
          style="width: 130px"
          @change="search"
        >
          <el-option v-for="s in severityOptions" :key="s.value" :label="s.label" :value="s.value" />
        </el-select>
        <el-select
          v-model="query.is_active"
          placeholder="状态"
          clearable
          style="width: 110px"
          @change="search"
        >
          <el-option v-for="s in ACTIVE_OPTIONS" :key="s.value" :label="s.label" :value="s.value" />
        </el-select>
        <el-button type="primary" @click="search">查询</el-button>
        <el-button @click="resetQuery">重置</el-button>
      </div>
      <div class="qms-toolbar__right">
        <TableColumnSettings :settings="columnSettings" />
        <el-button @click="openCategoryDialog">分类管理</el-button>
        <el-button type="primary" @click="openCreate">新增缺陷原因</el-button>
      </div>
    </div>

    <!-- 主体：左缺陷分类树 + 右列表 -->
    <div class="qms-split">
      <div class="qms-split__aside">
        <div class="qms-aside__title">缺陷分类</div>
        <el-tree
          ref="treeRef"
          :data="treeData"
          :props="{ label: 'name', children: 'children' }"
          node-key="id"
          highlight-current
          default-expand-all
          :expand-on-click-node="false"
          @node-click="onCategoryClick"
        >
          <template #default="{ data }">
            <span class="qms-tree-node">
              <span>{{ data.name }}</span>
              <span v-if="data.reason_count" class="qms-tree-count">{{ data.reason_count }}</span>
            </span>
          </template>
        </el-tree>
        <el-button link type="primary" style="margin-top: 8px" @click="clearCategory">
          显示全部
        </el-button>
      </div>

      <div class="qms-split__main">
        <el-table
          v-loading="loading"
          :data="rows"
          class="qms-table"
          border
          stripe
          height="100%"
        >
          <el-table-column v-for="column in visibleColumns" :key="column.key" :prop="column.key" :label="column.label" :min-width="column.minWidth" show-overflow-tooltip>
            <template #default="{ row }">
              <el-tag v-if="column.key === 'severity'" :type="SEVERITY_TAG_TYPE[row.severity] || 'info'" size="small">{{ row.severity_label || row.severity }}</el-tag>
              <el-tag v-else-if="column.key === 'is_active'" :type="row.is_active ? 'success' : 'info'" size="small">{{ row.is_active ? '启用' : '停用' }}</el-tag>
              <span v-else-if="column.key === 'category_name'">{{ row.category_name || '未归类' }}</span>
              <span v-else>{{ row[column.key] || '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="190" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
              <el-button link type="primary" @click="toggle(row)">
                {{ row.is_active ? '停用' : '启用' }}
              </el-button>
              <el-button link type="danger" @click="remove(row)">删除</el-button>
            </template>
          </el-table-column>
          <template #empty>
            <div style="padding: 24px 0; color: #989898">
              暂无缺陷原因，点击右上角「新增缺陷原因」开始维护
            </div>
          </template>
        </el-table>

        <div class="qms-pager">
          <el-pagination
            v-model:current-page="query.page"
            v-model:page-size="query.pageSize"
            :total="total"
            :page-sizes="[20, 30, 50, 100]"
            layout="total, sizes, prev, pager, next, jumper"
            @current-change="load"
            @size-change="onSizeChange"
          />
        </div>
      </div>
    </div>

    <!-- 缺陷原因编辑弹窗 -->
    <el-dialog
      v-model="dialogVisible"
      :title="form.id ? '编辑缺陷原因' : '新增缺陷原因'"
      width="800px"
      top="6vh"
      :close-on-click-modal="false"
      destroy-on-close
    >
      <div class="qms-dialog-body">
        <el-form ref="formRef" :model="form" :rules="rules" label-width="140px" label-position="right">
          <div class="qms-form-group">标识信息</div>
          <el-form-item label="缺陷编码" prop="code">
            <el-input v-model="form.code" style="width: 260px" placeholder="自动生成，可修改">
              <template #append>
                <el-button v-if="!form.id" @click="regenCode">重新生成</el-button>
              </template>
            </el-input>
          </el-form-item>
          <el-form-item label="缺陷名称" prop="name">
            <el-input v-model="form.name" style="width: 460px" placeholder="如 表面划痕、尺寸超差" />
          </el-form-item>
          <el-form-item label="缺陷分类">
            <el-tree-select
              v-model="form.category"
              :data="treeDataAll"
              :props="{ label: 'name', children: 'children' }"
              node-key="id"
              check-strictly
              clearable
              style="width: 320px"
              placeholder="可不选，表示暂未归类"
            />
          </el-form-item>
          <el-form-item label="严重程度" prop="severity">
            <el-select v-model="form.severity" style="width: 160px">
              <el-option
                v-for="s in severityOptions"
                :key="s.value"
                :label="s.label"
                :value="s.value"
              />
            </el-select>
            <span class="qms-hint">致命须升级，严重需开处理单，轻微可评估放行</span>
          </el-form-item>
          <el-form-item label="是否启用">
            <el-switch v-model="form.is_active" />
            <span class="qms-hint">停用后新建检验单时不可选</span>
          </el-form-item>

          <div class="qms-form-group">缺陷描述</div>
          <el-form-item label="缺陷描述">
            <el-input
              v-model="form.description"
              type="textarea"
              :rows="2"
              style="width: 520px"
              placeholder="该缺陷长什么样、在哪道工序容易发现，可空"
            />
          </el-form-item>

          <div class="qms-form-group">原因与措施</div>
          <el-form-item label="可能原因">
            <el-input
              v-model="form.cause_analysis"
              type="textarea"
              :rows="2"
              style="width: 520px"
              placeholder="产生该缺陷的常见原因（人机料法环），可空"
            />
          </el-form-item>
          <el-form-item label="责任部门">
            <el-select
              v-model="form.responsible_dept"
              filterable
              allow-create
              default-first-option
              clearable
              style="width: 200px"
              placeholder="可选择或手填"
            >
              <el-option v-for="d in deptOptions" :key="d" :label="d" :value="d" />
            </el-select>
          </el-form-item>
          <el-form-item label="建议处理措施">
            <el-input
              v-model="form.suggest_action"
              type="textarea"
              :rows="2"
              style="width: 520px"
              placeholder="针对该缺陷的纠正与预防措施建议，可空"
            />
          </el-form-item>
          <el-form-item label="备注">
            <el-input v-model="form.remark" type="textarea" :rows="2" style="width: 520px" />
          </el-form-item>
        </el-form>
      </div>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <!-- 分类管理弹窗 -->
    <el-dialog v-model="categoryVisible" title="缺陷分类管理" width="800px" top="8vh">
      <div class="qms-dialog-body">
        <div class="qms-cat-bar">
          <el-input v-model="catForm.name" placeholder="分类名称（必填）" style="width: 170px" />
          <el-input v-model="catForm.code" placeholder="分类编码（自动，可改）" style="width: 167px" @input="catCodeRequest++" />
          <el-select
            v-model="catForm.suggestName"
            filterable
            allow-create
            clearable
            placeholder="常用分类"
            style="width: 150px; margin-left: 8px"
            @change="onSuggestChange"
          >
            <el-option v-for="c in catSuggestions" :key="c" :label="c" :value="c" />
          </el-select>
          <el-tree-select
            v-model="catForm.parent"
            :data="treeDataAll"
            :props="{ label: 'name', children: 'children' }"
            node-key="id"
            check-strictly
            clearable
            placeholder="上级分类（可空）"
            style="width: 200px; margin-left: 8px"
          />
          <el-button type="primary" style="margin-left: 8px" @click="addCategory">
            {{ catForm.id ? '保存修改' : '新增分类' }}
          </el-button>
          <el-button v-if="catForm.id" @click="resetCatForm">取消</el-button>
        </div>
        <el-table :data="flatCategories" class="qms-table" border size="small" height="400">
          <el-table-column label="分类名称" min-width="180">
            <template #default="{ row }">
              <span :style="{ paddingLeft: (row.level - 1) * 16 + 'px' }">{{ row.name }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="path_name" label="完整路径" min-width="200" show-overflow-tooltip />
          <el-table-column prop="level" label="层级" width="70" align="center" />
          <el-table-column prop="reason_count" label="缺陷数" width="80" align="center" />
          <el-table-column label="状态" width="70" align="center">
            <template #default="{ row }">
              <el-tag :type="row.is_active ? 'success' : 'info'" size="small">
                {{ row.is_active ? '启用' : '停用' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="120" align="center">
            <template #default="{ row }">
              <el-button link type="primary" @click="editCategory(row)">编辑</el-button>
              <el-button link type="danger" @click="removeCategory(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
      <template #footer>
        <el-button type="primary" @click="closeCategoryDialog">完成</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { unwrapDetail } from '@/api/request'
import { suggestBusinessCode } from '@/api/businessCode'
import {
  ACTIVE_OPTIONS,
  SEVERITY_OPTIONS,
  SEVERITY_TAG_TYPE,
  createCategory,
  createReason,
  deleteCategory,
  deleteReason,
  getCategoryTree,
  getReason,
  getReasonOptions,
  listReasons,
  nextReasonCode,
  toggleReasonStatus,
  updateCategory,
  updateReason,
  type DefectCategory,
  type DefectReason,
} from '@/api/qcDefect'
import TableColumnSettings from '@/components/TableColumnSettings.vue'
import { useTableColumns } from '@/composables/useTableColumns'
import { useUserStore } from '@/stores/user'

const user = useUserStore()
const loading = ref(false)
const saving = ref(false)
const rows = ref<DefectReason[]>([])
const total = ref(0)
const treeData = ref<DefectCategory[]>([])
/** 含停用分类的完整树，供编辑弹窗与分类管理弹窗选择上级用 */
const treeDataAll = ref<DefectCategory[]>([])
const flatCategories = ref<DefectCategory[]>([])
const columnSettings = useTableColumns({
  accountKey: () => user.user?.id, pageKey: 'qc-defect-reason',
  columns: [
    { key: 'code', label: '缺陷编码', minWidth: 110 },
    { key: 'name', label: '缺陷名称', minWidth: 150 },
    { key: 'category_name', label: '分类', minWidth: 160 },
    { key: 'severity', label: '严重程度', minWidth: 100 },
    { key: 'responsible_dept', label: '责任部门', minWidth: 110 },
    { key: 'is_active', label: '状态', minWidth: 80 },
  ],
})
const visibleColumns = columnSettings.visibleColumns
const severityOptions = ref(SEVERITY_OPTIONS)
const deptOptions = ref<string[]>([])
const catSuggestions = ref<string[]>([])

const query = reactive({
  keyword: '',
  severity: '',
  is_active: '',
  category_tree: null as number | null,
  page: 1,
  pageSize: 30,
})

const dialogVisible = ref(false)
const categoryVisible = ref(false)
const formRef = ref()
const treeRef = ref()

const catForm = reactive({
  id: null as number | null,
  name: '',
  parent: null as number | null,
  suggestName: '',
  code: '',
})
let catCodeRequest = 0
async function suggestCategoryCode() {
  const request = ++catCodeRequest
  try {
    const code = await suggestBusinessCode('quality.defect-categories')
    if (request === catCodeRequest && categoryVisible.value && !catForm.id) catForm.code = code
  } catch { /* 留空由保存接口生成 */ }
}

const form = reactive<DefectReason>(emptyReason())

function emptyReason(): DefectReason {
  return {
    code: '',
    name: '',
    category: null,
    severity: 'MAJOR',
    description: '',
    cause_analysis: '',
    responsible_dept: '',
    suggest_action: '',
    is_active: true,
    remark: '',
  }
}

const rules = {
  code: [
    { required: true, message: '请输入缺陷编码', trigger: 'blur' },
    {
      pattern: /^[A-Za-z0-9_\-.]+$/,
      message: '只能含字母、数字、下划线、中划线、小数点',
      trigger: 'blur',
    },
  ],
  name: [{ required: true, message: '请输入缺陷名称', trigger: 'blur' }],
  severity: [{ required: true, message: '请选择严重程度', trigger: 'change' }],
}

async function load() {
  loading.value = true
  try {
    const params: Record<string, unknown> = { page: query.page, pageSize: query.pageSize }
    if (query.keyword) params.search = query.keyword
    if (query.severity) params.severity = query.severity
    if (query.is_active) params.is_active = query.is_active
    if (query.category_tree) params.category_tree = query.category_tree
    const res = await listReasons(params)
    rows.value = res.data.records
    total.value = res.data.total
  } catch (e) {
    ElMessage.error('加载失败，请确认后端已启动')
  } finally {
    loading.value = false
  }
}

function search() {
  query.page = 1
  load()
}

/** 改每页条数后回到第 1 页，避免停在高页码时列表空白 */
function onSizeChange() {
  query.page = 1
  load()
}

function resetQuery() {
  query.keyword = ''
  query.severity = ''
  query.is_active = ''
  query.category_tree = null
  treeRef.value?.setCurrentKey(null)
  search()
}

async function loadTree() {
  const [only, all] = await Promise.all([getCategoryTree(false), getCategoryTree(true)])
  treeData.value = only.data
  treeDataAll.value = all.data
  flatCategories.value = flatten(all.data)
}

function flatten(nodes: DefectCategory[], out: DefectCategory[] = []): DefectCategory[] {
  for (const n of nodes) {
    out.push(n)
    if (n.children?.length) flatten(n.children, out)
  }
  return out
}

function onCategoryClick(data: DefectCategory) {
  query.category_tree = data.id
  query.page = 1
  load()
}

function clearCategory() {
  query.category_tree = null
  treeRef.value?.setCurrentKey(null)
  load()
}

async function openCreate() {
  Object.assign(form, emptyReason())
  // 从左侧树进入新增时，默认带上当前选中的分类，少点一次
  if (query.category_tree) form.category = query.category_tree
  dialogVisible.value = true
  await regenCode()
}

async function regenCode() {
  try {
    const res = await nextReasonCode()
    form.code = res.data.code
  } catch {
    // 取号失败不阻塞，用户可手填
  }
}

async function openEdit(row: DefectReason) {
  try {
    // 详情接口返回裸实体，用 unwrapDetail 兼容有无 data 信封两种形状
    const detail = unwrapDetail<DefectReason>(await getReason(row.id!))
    Object.assign(form, detail)
    dialogVisible.value = true
  } catch {
    ElMessage.error('读取详情失败')
  }
}

async function save() {
  try {
    await formRef.value?.validate()
  } catch {
    return
  }
  saving.value = true
  try {
    const payload = { ...form }
    if (form.id) {
      await updateReason(form.id, payload)
      ElMessage.success('已保存')
    } else {
      await createReason(payload)
      ElMessage.success('已创建')
    }
    dialogVisible.value = false
    await Promise.all([load(), loadTree()])
  } catch (e: any) {
    ElMessage.error(pickError(e, '保存失败'))
  } finally {
    saving.value = false
  }
}

async function toggle(row: DefectReason) {
  try {
    const res = await toggleReasonStatus(row.id!)
    ElMessage.success(res.data.is_active ? '已启用' : '已停用')
    await Promise.all([load(), loadTree()])
  } catch {
    ElMessage.error('操作失败')
  }
}

async function remove(row: DefectReason) {
  try {
    await ElMessageBox.confirm(`确认删除缺陷原因「${row.code} ${row.name}」？`, '提示', {
      type: 'warning',
    })
  } catch {
    return
  }
  try {
    await deleteReason(row.id!)
    ElMessage.success('已删除')
    await Promise.all([load(), loadTree()])
  } catch (e: any) {
    ElMessage.error(pickError(e, '删除失败，该缺陷原因可能已被检验单引用，请改为停用'))
  }
}

// ---- 分类管理 ----
function openCategoryDialog() {
  categoryVisible.value = true
  resetCatForm()
  loadTree()
}

function closeCategoryDialog() {
  categoryVisible.value = false
  resetCatForm()
  loadTree()
}

function resetCatForm() {
  catForm.id = null
  catForm.name = ''
  catForm.parent = null
  catForm.suggestName = ''
  catForm.code = ''
  if (categoryVisible.value) void suggestCategoryCode()
}

function onSuggestChange(val: string) {
  if (val) catForm.name = val
}

async function addCategory() {
  if (!catForm.name.trim()) {
    ElMessage.warning('请输入分类名称')
    return
  }
  try {
    if (catForm.id) {
      await updateCategory(catForm.id, {
        name: catForm.name.trim(),
        code: catForm.code.trim(),
        parent: catForm.parent,
        sort: 0,
        is_active: true,
      } as Partial<DefectCategory>)
      ElMessage.success('已保存')
    } else {
      await createCategory({
        name: catForm.name.trim(),
        code: catForm.code.trim(),
        parent: catForm.parent,
        sort: 0,
        is_active: true,
      } as Partial<DefectCategory>)
      ElMessage.success('已新增')
    }
    resetCatForm()
    await Promise.all([loadTree(), load()])
  } catch (e: any) {
    ElMessage.error(pickError(e, '操作失败'))
  }
}

function editCategory(row: DefectCategory) {
  catForm.id = row.id
  catCodeRequest++
  catForm.name = row.name
  catForm.code = row.code ?? ''
  catForm.parent = row.parent
  catForm.suggestName = ''
}

async function removeCategory(row: DefectCategory) {
  try {
    await ElMessageBox.confirm(`确认删除分类「${row.name}」？`, '提示', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteCategory(row.id)
    ElMessage.success('已删除')
    await loadTree()
  } catch (e: any) {
    ElMessage.error(pickError(e, '删除失败，该分类下还有子分类或缺陷原因，请改为停用'))
  }
}

/** 从后端错误响应里取第一句中文提示，避免直接把英文报错抛给用户。 */
function pickError(e: any, fallback: string): string {
  const d = e?.response?.data
  if (typeof d === 'string' && d) return d
  if (d && typeof d === 'object') {
    if (d.msg) return String(d.msg)
    const first = Object.values(d)[0]
    if (Array.isArray(first) && first.length) return String(first[0])
    if (first && typeof first === 'string') return first
  }
  return fallback
}

onMounted(async () => {
  load()
  await loadTree()
  try {
    const opt = await getReasonOptions()
    severityOptions.value = opt.data.severities
    deptOptions.value = opt.data.depts
    catSuggestions.value = opt.data.categories
  } catch {
    // 用本地默认值兜底
  }
})
</script>

<style scoped>
.qms-split {
  display: flex;
  gap: 12px;
  align-items: stretch;
  min-height: 0;
}
.qms-split__aside {
  width: 220px;
  flex: none;
  background: #fff;
  border: 1px solid #ebeef5;
  border-radius: 4px;
  padding: 10px 8px;
  max-height: calc(100vh - 250px);
  overflow: auto;
}
.qms-split__main {
  flex: 1;
  min-width: 0;
}
.qms-aside__title {
  font-size: 13px;
  font-weight: 600;
  color: #303133;
  margin-bottom: 8px;
  padding-left: 4px;
}
.qms-tree-node {
  display: flex;
  justify-content: space-between;
  width: 100%;
  padding-right: 6px;
  font-size: 13px;
}
.qms-tree-count {
  color: #989898;
  font-size: 12px;
}
.qms-form-group {
  font-size: 13px;
  font-weight: 600;
  color: #303133;
  margin: 4px 0 10px;
  padding: 6px 0 6px 8px;
  border-left: 3px solid #0098ee;
  background: #f5f9fd;
}
.qms-hint {
  font-size: 12px;
  color: #989898;
  margin-left: 10px;
}
.qms-dialog-body {
  max-height: 68vh;
  overflow-y: auto;
  padding-right: 6px;
}
.qms-cat-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0;
  margin-bottom: 8px;
}
</style>