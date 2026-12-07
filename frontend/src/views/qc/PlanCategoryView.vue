<template>
  <div class="qms-page">
    <div class="qms-toolbar">
      <div class="qms-toolbar__left">
        <el-input v-model="keyword" placeholder="分类名称 / 编码" clearable style="width: 200px" @keyup.enter="search" @clear="search" />
        <el-select v-model="statusFilter" placeholder="状态" clearable style="width: 120px" @change="search">
          <el-option label="启用" value="enabled" />
          <el-option label="停用" value="disabled" />
        </el-select>
        <el-button type="primary" @click="search">查询</el-button>
        <el-button @click="resetQuery">重置</el-button>
      </div>
      <div class="qms-toolbar__right">
        <TableColumnSettings :settings="columnSettings" />
        <el-button type="primary" @click="openEditor()">新增分类</el-button>
      </div>
    </div>

    <div class="qms-page__body">
      <el-table v-loading="loading" :data="rows" class="qms-table" row-key="id" border stripe height="100%" empty-text="暂无方案分类">
        <!-- 业务列读取用户偏好；操作列始终固定在右边。 -->
        <el-table-column v-for="column in visibleColumns" :key="column.key" :prop="column.key"
          :label="column.label" :width="column.width" :min-width="column.minWidth"
          :align="column.align" :show-overflow-tooltip="column.tooltip">
          <template #default="{ row }">
            <el-tag v-if="column.key === 'is_active'" :type="row.is_active ? 'success' : 'info'" size="small">{{ row.is_active ? '启用' : '停用' }}</el-tag>
            <template v-else>{{ row[column.key] === '' ? '—' : row[column.key] }}</template>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" :disabled="mutating" @click="openEditor(row)">编辑</el-button>
            <el-button link type="primary" :disabled="mutating" @click="changeStatus(row)">{{ row.is_active ? '停用' : '启用' }}</el-button>
            <el-tooltip v-if="row.plan_count > 0" content="已被质检方案使用，不能删除，可改为停用">
              <span><el-button link type="danger" disabled>删除</el-button></span>
            </el-tooltip>
            <el-button v-else link type="danger" :disabled="mutating" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <div class="qms-pager">
      <el-pagination v-model:current-page="page" v-model:page-size="pageSize" :total="total"
        :page-sizes="[20, 30, 50, 100]" layout="total, sizes, prev, pager, next, jumper"
        @current-change="load" @size-change="search" />
    </div>

    <el-dialog v-model="editorVisible" :title="editingId === null ? '新增方案分类' : '编辑方案分类'" width="520px"
      :close-on-click-modal="false" :show-close="!saving" :close-on-press-escape="!saving">
      <el-form ref="formRef" :model="form" :rules="rules" :disabled="saving" label-width="110px" @submit.prevent="save">
        <el-form-item label="分类名称" prop="name">
          <el-input v-model="form.name" maxlength="64" placeholder="如：原料检、过程检、出货检" />
        </el-form-item>
        <el-form-item label="分类编码" prop="code">
          <el-input v-model="form.code" maxlength="32" placeholder="可空" />
        </el-form-item>
        <el-form-item label="排序" prop="sort">
          <el-input-number v-model="form.sort" :precision="0" :min="-2147483648" :max="2147483647" />
          <span class="field-note">数字越小越靠前</span>
        </el-form-item>
        <el-form-item label="状态">
          <el-switch v-model="form.is_active" active-text="启用" inactive-text="停用" />
          <div class="field-note">停用后不能分配给新方案，已使用的方案保留原分类。</div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="saving" @click="editorVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { nextTick, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { isAxiosError } from 'axios'
import TableColumnSettings from '@/components/TableColumnSettings.vue'
import { useTableColumns } from '@/composables/useTableColumns'
import { useUserStore } from '@/stores/user'
import {
  createPlanCategory, deletePlanCategory, listPlanCategories, updatePlanCategory,
  type PlanCategoryForm, type PlanCategoryRow,
} from '@/api/qcPlanCategory'

const userStore = useUserStore()
const columnSettings = useTableColumns({
  accountKey: () => userStore.user?.id,
  pageKey: 'qc-plan-category',
  columns: [
    { key: 'name', label: '分类名称', minWidth: 180, tooltip: true },
    { key: 'code', label: '分类编码', minWidth: 140, tooltip: true },
    { key: 'sort', label: '排序', width: 90, align: 'center' },
    { key: 'plan_count', label: '引用方案数', width: 110, align: 'center' },
    { key: 'is_active', label: '状态', width: 90, align: 'center' },
  ] as const,
})
const { visibleColumns } = columnSettings

const rows = ref<PlanCategoryRow[]>([])
const keyword = ref('')
const statusFilter = ref('')
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const loading = ref(false)
const mutating = ref(false)
const saving = ref(false)
const editorVisible = ref(false)
const formRef = ref<FormInstance>()
const editingId = ref<number | null>(null)
const defaults = (): PlanCategoryForm => ({ name: '', code: '', sort: 0, is_active: true })
const form = reactive(defaults())
const rules: FormRules<PlanCategoryForm> = {
  name: [{ required: true, whitespace: true, message: '请输入分类名称', trigger: 'blur' }],
  sort: [{ required: true, type: 'integer', message: '请输入整数排序', trigger: 'change' }],
}

function errorMessage(error: unknown, fallback: string) {
  if (!isAxiosError(error)) return fallback
  const data = error.response?.data
  if (!data || typeof data !== 'object') return fallback
  if (typeof data.msg === 'string' && data.msg) return data.msg
  for (const [key, label] of Object.entries({ name: '分类名称', code: '分类编码', sort: '排序', is_active: '状态' })) {
    if (Array.isArray(data[key]) && data[key].length) return `${label}：${data[key][0]}`
  }
  return typeof data.detail === 'string' ? data.detail : fallback
}

let loadId = 0
async function load() {
  // 快速切换筛选时只展示最后一笔请求的结果。
  const id = ++loadId
  loading.value = true
  try {
    const { data } = await listPlanCategories({
      page: page.value, pageSize: pageSize.value, search: keyword.value.trim() || undefined,
      is_active: statusFilter.value ? statusFilter.value === 'enabled' : undefined,
    })
    if (id !== loadId) return
    rows.value = data.records
    total.value = data.total
  } catch (error) {
    if (id !== loadId) return
    rows.value = []
    total.value = 0
    ElMessage.error(errorMessage(error, '加载方案分类失败'))
  } finally {
    if (id === loadId) loading.value = false
  }
}

function search() {
  page.value = 1
  void load()
}

function resetQuery() {
  keyword.value = ''
  statusFilter.value = ''
  search()
}

function openEditor(row?: PlanCategoryRow) {
  editingId.value = row?.id ?? null
  Object.assign(form, row ? { name: row.name, code: row.code, sort: row.sort, is_active: row.is_active } : defaults())
  editorVisible.value = true
  void nextTick(() => formRef.value?.clearValidate())
}

async function save() {
  if (saving.value || !formRef.value) return
  saving.value = true
  try {
    if (!await formRef.value.validate().catch(() => false)) return
    const payload = { ...form, name: form.name.trim(), code: form.code.trim() }
    if (editingId.value === null) await createPlanCategory(payload)
    else await updatePlanCategory(editingId.value, payload)
    ElMessage.success('分类已保存')
    editorVisible.value = false
    // 编辑操作可能将本页最后一行移出当前筛选结果。
    search()
  } catch (error) {
    ElMessage.error(errorMessage(error, '保存分类失败'))
  } finally {
    saving.value = false
  }
}

async function changeStatus(row: PlanCategoryRow) {
  mutating.value = true
  try {
    if (row.is_active) {
      const confirmed = await ElMessageBox.confirm(`停用「${row.name}」后，新方案不能再选择该分类，已有方案不受影响。`, '停用确认', { type: 'warning' }).then(() => true, () => false)
      if (!confirmed) return
    }
    await updatePlanCategory(row.id, { is_active: !row.is_active })
    ElMessage.success(row.is_active ? '分类已停用' : '分类已启用')
    if (statusFilter.value && page.value > 1 && rows.value.length === 1) page.value--
    await load()
  } catch (error) {
    ElMessage.error(errorMessage(error, '更新分类状态失败'))
  } finally {
    mutating.value = false
  }
}

async function remove(row: PlanCategoryRow) {
  mutating.value = true
  try {
    const confirmed = await ElMessageBox.confirm(`确认删除方案分类「${row.name}」？`, '删除确认', { type: 'warning' }).then(() => true, () => false)
    if (!confirmed) return
    await deletePlanCategory(row.id)
    ElMessage.success('分类已删除')
    if (page.value > 1 && rows.value.length === 1) page.value--
    await load()
  } catch (error) {
    ElMessage.error(errorMessage(error, '删除分类失败'))
    await load()
  } finally {
    mutating.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.field-note { margin-left: 8px; color: var(--el-text-color-secondary); font-size: 12px; }
</style>
