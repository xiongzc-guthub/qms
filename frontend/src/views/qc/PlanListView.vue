<template>
  <div class="qms-page">
    <!-- 工具栏：搜索条件与操作按钮 -->
    <div class="qms-toolbar">
      <div class="qms-toolbar__left">
        <el-input
          v-model="query.keyword"
          placeholder="方案编号 / 名称"
          clearable
          style="width: 200px"
          @keyup.enter="search"
          @clear="search"
        />
        <el-select v-model="query.category" placeholder="方案分类" clearable style="width: 140px" @change="search">
          <el-option v-for="c in categories" :key="c.id" :label="c.name" :value="c.id" />
        </el-select>
        <el-select v-model="query.status" placeholder="状态" clearable style="width: 120px" @change="search">
          <el-option v-for="s in STATUS_OPTIONS" :key="s.value" :label="s.label" :value="s.value" />
        </el-select>
        <el-button type="primary" @click="search">查询</el-button>
        <el-button @click="resetQuery">重置</el-button>
      </div>
      <div class="qms-toolbar__right">
        <TableColumnSettings :settings="tableSettings" />
        <el-button type="primary" @click="openCreate">新增方案</el-button>
      </div>
    </div>

    <!-- 数据表格：外层 flex 容器决定高度，表格自适应撑满，不再写死 calc(100vh-260px) -->
    <div class="qms-page__body">
      <el-table
        v-loading="loading"
        :data="rows"
        class="qms-table"
        border
        stripe
        height="100%"
      >
        <el-table-column v-for="col in visibleColumns" :key="col.key" :prop="col.key" :label="col.label"
          :width="col.width" :min-width="col.key === 'name' || col.key === 'method_names' ? 180 : 90" show-overflow-tooltip>
          <template v-if="col.key === 'method_names'" #default="{ row }">
            <el-tag v-for="m in row.method_names" :key="m" size="small" type="info" class="qms-tag-gap">{{ m }}</el-tag>
          </template>
          <template v-else-if="col.key === 'need_serial'" #default="{ row }">{{ row.need_serial ? '必填' : '不填' }}</template>
          <template v-else-if="col.key === 'status_label'" #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small">{{ row.status_label }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="190" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button link type="primary" @click="toggle(row)">
              {{ row.status === 'ENABLED' ? '停用' : '启用' }}
            </el-button>
            <el-button link type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div style="padding: 24px 0; color: #989898">暂无数据，点击右上角「新增方案」开始配置</div>
        </template>
      </el-table>
    </div>

    <!-- 分页：贴卡片底部，48px 高 -->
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

    <!-- 编辑弹窗：按参考站规格 800×600，标签右对齐 140px -->
    <el-dialog
      v-model="dialogVisible"
      :title="form.id ? '编辑质检方案' : '新增质检方案'"
      width="800px"
      top="6vh"
      :close-on-click-modal="false"
      destroy-on-close
    >
      <div class="qms-dialog-body">
        <el-form ref="formRef" :model="form" :rules="rules" label-width="140px" label-position="right">
          <el-form-item label="方案编号" prop="plan_no">
            <el-input v-model="form.plan_no" placeholder="字母数字，如 QP-RAW-001" style="width: 260px" />
          </el-form-item>
          <el-form-item label="方案名称" prop="name">
            <el-input v-model="form.name" placeholder="请输入方案名称" style="width: 460px" />
          </el-form-item>
          <el-form-item label="方案分类">
            <el-select v-model="form.category" placeholder="请选择" clearable style="width: 260px">
              <el-option v-for="c in categories" :key="c.id" :label="c.name + (c.is_active ? '' : '（停用）')" :value="c.id" :disabled="!c.is_active && c.id !== originalCategory" />
            </el-select>
          </el-form-item>
          <el-form-item label="默认单位">
            <el-input v-model="form.default_unit" placeholder="如 Pcs" style="width: 260px" />
          </el-form-item>
          <el-form-item label="填写检验产品序列号">
            <el-switch v-model="form.need_serial" />
          </el-form-item>
          <el-form-item label="检验依据">
            <el-upload
              :action="uploadAction"
              :headers="uploadHeaders"
              :limit="1"
              :show-file-list="true"
              :on-success="onGuideUploaded"
              :on-remove="onGuideRemoved"
              accept=".pdf,.doc,.docx,.jpg,.png"
            >
              <el-button>上传检验指导书</el-button>
              <template #tip>
                <div class="qms-upload-tip">支持 PDF、Word、图片。当前：{{ guideFileName }}</div>
              </template>
            </el-upload>
          </el-form-item>
          <el-form-item label="备注">
            <el-input v-model="form.remark" type="textarea" :rows="2" style="width: 460px" />
          </el-form-item>
        </el-form>

        <!-- 检验方式 -->
        <div class="qms-section">
          <div class="qms-section__head">
            <span class="qms-section__title">检验方式</span>
            <el-button link type="primary" @click="addMethod">+ 添加检验方式</el-button>
          </div>
          <el-table :data="form.methods" class="qms-table" border size="small">
            <el-table-column label="检验方式" width="160">
              <template #default="{ row }">
                <el-select v-model="row.method" size="small" placeholder="选择">
                  <el-option v-for="m in METHOD_OPTIONS" :key="m.value" :label="m.label" :value="m.value" />
                </el-select>
              </template>
            </el-table-column>
            <el-table-column label="检验标准" width="120">
              <template #default="{ row }">
                <el-select v-model="row.standard" size="small">
                  <el-option v-for="s in STANDARD_OPTIONS" :key="s.value" :label="s.label" :value="s.value" />
                </el-select>
              </template>
            </el-table-column>
            <el-table-column label="质检员检验" width="100" align="center">
              <template #default="{ row }">
                <el-switch v-model="row.need_inspector" size="small" />
              </template>
            </el-table-column>
            <el-table-column label="备注" min-width="150">
              <template #default="{ row }">
                <el-input v-model="row.remark" size="small" placeholder="可空" />
              </template>
            </el-table-column>
            <el-table-column label="操作" width="60" align="center">
              <template #default="{ $index }">
                <el-button link type="danger" @click="form.methods.splice($index, 1)">删</el-button>
              </template>
            </el-table-column>
            <template #empty>
              <div style="padding: 8px; color: #989898; font-size: 12px">至少添加一个检验方式</div>
            </template>
          </el-table>
        </div>

        <div class="qms-section">
          <div class="qms-section__head">
            <span class="qms-section__title">检验项目（{{ form.items.length }} 项）</span>
            <el-button link type="primary" @click="itemsVisible = true">配置检验项目</el-button>
          </div>
          <p class="qms-section__hint">支持从项目库选取，也可手动添加；方案保存后才生效。</p>
        </div>

        <!-- 首检触发条件 -->
        <div class="qms-section">
          <div class="qms-section__head">
            <span class="qms-section__title">首检触发条件</span>
            <span class="qms-section__hint">勾选后，满足条件时必须重新做首检</span>
          </div>
          <div class="qms-trigger-grid">
            <label v-for="(label, key) in triggerLabels" :key="key" class="qms-trigger-item">
              <el-checkbox v-model="form.trigger_config[key as string]" />
              <span>{{ label }}</span>
            </label>
          </div>
        </div>
      </div>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <!-- 检验项目弹窗 -->
    <el-dialog v-model="itemsVisible" title="配置检验项目" width="min(1100px, 96vw)" top="8vh" append-to-body :close-on-click-modal="false">
      <div class="qms-dialog-body">
        <el-select id="plan-item-library-search" v-model="selectedLibraryId" filterable remote :remote-method="searchLibrary" :loading="libraryLoading"
          placeholder="输入项目编码或名称搜索启用项目" style="width: 310px; margin-right: 8px" @visible-change="onLibraryOpen">
          <el-option v-for="item in libraryOptions" :key="item.id" :label="`${item.code} · ${item.name}`" :value="item.id!" />
        </el-select>
        <el-button type="primary" :disabled="!selectedLibraryId" @click="addLibraryItem">加入方案</el-button>
        <el-button @click="addItem">手动添加</el-button>
        <p class="qms-section__hint">项目库的名称、标准和工具复制到方案后可调整；适用检验方式留空表示全部。</p>
        <el-table :data="form.items" class="qms-table" border size="small" height="420">
          <el-table-column label="来源" width="130">
            <template #default="{ row }">{{ row.item_library_code ?? (row.item_library ? `项目库 #${row.item_library}` : '手动录入') }}</template>
          </el-table-column>
          <el-table-column label="检验项目" width="150">
            <template #default="{ row }">
              <el-input v-model="row.name" size="small" placeholder="如 外观" />
            </template>
          </el-table-column>
          <el-table-column label="标准" min-width="200">
            <template #default="{ row }">
              <el-input v-model="row.standard" size="small" placeholder="如 无划痕" />
            </template>
          </el-table-column>
          <el-table-column label="工具" width="110">
            <template #default="{ row }">
              <el-input v-model="row.tool" size="small" placeholder="如 目视" />
            </template>
          </el-table-column>
          <el-table-column label="适用检验方式" width="220">
            <template #default="{ row }">
              <el-select v-model="row.methods" size="small" multiple collapse-tags>
                <el-option v-for="m in METHOD_OPTIONS" :key="m.value" :label="m.label" :value="m.value" />
              </el-select>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="60" align="center">
            <template #default="{ $index }">
              <el-button link type="danger" @click="form.items.splice($index, 1)">删</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
      <template #footer>
        <el-button type="primary" @click="itemsVisible = false">完成</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { unwrapDetail } from '@/api/request'
import { listQcItems, type QcItemLibrary } from '@/api/qcItem'
import TableColumnSettings from '@/components/TableColumnSettings.vue'
import { useTableColumns } from '@/composables/useTableColumns'
import { useUserStore } from '@/stores/user'
import {
  METHOD_OPTIONS,
  STANDARD_OPTIONS,
  STATUS_OPTIONS,
  createPlan,
  deletePlan,
  getPlan,
  getTriggerTemplate,
  listCategories,
  listPlans,
  togglePlanStatus,
  updatePlan,
  type PlanCategory,
  type QcPlan,
} from '@/api/qcPlan'

const loading = ref(false)
const saving = ref(false)
const rows = ref<QcPlan[]>([])
const total = ref(0)
const categories = ref<PlanCategory[]>([])
const originalCategory = ref<number | null>(null)
const libraryOptions = ref<QcItemLibrary[]>([])
const selectedLibraryId = ref<number>()
const libraryLoading = ref(false)
let libraryRequest = 0
const userStore = useUserStore()
const tableSettings = useTableColumns({
  pageKey: 'qc-plan', accountKey: () => userStore.user?.username,
  columns: [
    { key: 'plan_no', label: '方案编号', width: 150 },
    { key: 'name', label: '方案名称' },
    { key: 'category_name', label: '方案分类', width: 110 },
    { key: 'method_names', label: '检验方式' },
    { key: 'item_count', label: '检验项目', width: 90 },
    { key: 'need_serial', label: '序列号', width: 80 },
    { key: 'status_label', label: '状态', width: 90 },
    { key: 'created_by_name', label: '创建人', width: 120 },
  ],
})
const { visibleColumns } = tableSettings

const query = reactive({ keyword: '', category: null as number | null, status: '', page: 1, pageSize: 30 })

const dialogVisible = ref(false)
const itemsVisible = ref(false)
const formRef = ref()
const triggerLabels = ref<Record<string, string>>({})
const guideFileName = ref('未上传')

const uploadAction = '/api/v1/qc/plans/upload-guide/'
const uploadHeaders = { Authorization: 'Bearer ' + (localStorage.getItem('qms_token') || '') }

const form = reactive<QcPlan>(emptyPlan())

function emptyPlan(): QcPlan {
  return {
    plan_no: '',
    name: '',
    category: null,
    status: 'DRAFT',
    need_serial: false,
    default_unit: 'Pcs',
    remark: '',
    trigger_config: {},
    methods: [{ method: 'FIRST', standard: 'SAMPLE', need_inspector: true, remark: '' }],
    items: [],
  }
}

const rules = {
  plan_no: [
    { required: true, message: '请输入方案编号', trigger: 'blur' },
    { pattern: /^[A-Za-z0-9_-]{2,32}$/, message: '只能包含字母、数字、下划线、中划线', trigger: 'blur' },
  ],
  name: [{ required: true, message: '请输入方案名称', trigger: 'blur' }],
}

function statusTagType(s: string) {
  return s === 'ENABLED' ? 'success' : s === 'DISABLED' ? 'info' : 'warning'
}

async function load() {
  loading.value = true
  try {
    const params: Record<string, unknown> = { page: query.page, pageSize: query.pageSize }
    if (query.keyword) params.search = query.keyword
    if (query.category) params.category = query.category
    if (query.status) params.status = query.status
    const res = await listPlans(params)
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

function resetQuery() {
  query.keyword = ''
  query.category = null
  query.status = ''
  search()
}

/** 改每页条数后回到第 1 页，否则停在第 N 页会出现空白列表 */
function onSizeChange() {
  query.page = 1
  load()
}

async function openCreate() {
  Object.assign(form, emptyPlan(), { id: undefined, guide_file: undefined })
  originalCategory.value = null
  selectedLibraryId.value = undefined
  const tpl = await getTriggerTemplate()
  form.trigger_config = { ...tpl.data.config }
  triggerLabels.value = tpl.data.labels
  guideFileName.value = '未上传'
  dialogVisible.value = true
}

async function openEdit(row: QcPlan) {
  // 详情接口直接返回方案对象本身（没有 code/msg/data 信封），用 unwrapDetail 统一取值，
  // 直接写 res.data 会取到 undefined，弹窗永远打不开（点了像没反应）。
  try {
    const detail = unwrapDetail<QcPlan>(await getPlan(row.id!))
    Object.assign(form, detail)
    form.methods = detail.methods?.length ? detail.methods : emptyPlan().methods
    form.items = detail.items || []
    originalCategory.value = detail.category
    selectedLibraryId.value = undefined
    if (!Object.keys(form.trigger_config || {}).length) {
      const tpl = await getTriggerTemplate()
      form.trigger_config = { ...tpl.data.config }
    }
    if (!Object.keys(triggerLabels.value).length) {
      const tpl = await getTriggerTemplate()
      triggerLabels.value = tpl.data.labels
    }
    guideFileName.value = detail.guide_file_url ? '已上传' : '未上传'
    dialogVisible.value = true
  } catch (e) {
    ElMessage.error('读取方案详情失败，请确认后端已启动')
  }
}

function addMethod() {
  form.methods.push({ method: 'PROCESS', standard: 'SAMPLE', need_inspector: true, remark: '' })
}

function addItem() {
  form.items.push({ name: '', standard: '', tool: '', methods: [], remark: '' })
}

function onLibraryOpen(open: boolean) {
  if (open && !selectedLibraryId.value) void searchLibrary('')
}

async function searchLibrary(keyword: string) {
  const requestId = ++libraryRequest
  libraryLoading.value = true
  try {
    const result = await listQcItems({ status: 'ENABLED', search: keyword.trim(), pageSize: 30 })
    if (requestId === libraryRequest) libraryOptions.value = result.data.records
  } catch {
    if (requestId === libraryRequest) {
      libraryOptions.value = []
      ElMessage.error('读取检验项目库失败')
    }
  } finally {
    if (requestId === libraryRequest) libraryLoading.value = false
  }
}

function addLibraryItem() {
  const item = libraryOptions.value.find((entry) => entry.id === selectedLibraryId.value)
  if (!item?.id) return
  if (form.items.some((row) => row.item_library === item.id)) {
    ElMessage.warning('此项目已加入方案')
    return
  }
  form.items.push({ item_library: item.id, item_library_code: item.code, name: item.name,
    standard: item.standard, tool: item.tool, methods: [], remark: '' })
  selectedLibraryId.value = undefined
}

function onGuideUploaded(resp: any) {
  if (resp?.data?.file) {
    form.guide_file = resp.data.file
    guideFileName.value = resp.data.name || '已上传'
    ElMessage.success('检验指导书已上传')
  }
}

function onGuideRemoved() {
  form.guide_file = ''
  guideFileName.value = '未上传'
}

async function save() {
  await formRef.value?.validate()
  if (!form.methods.length) {
    ElMessage.warning('请至少添加一个检验方式')
    return
  }
  saving.value = true
  try {
    const payload: Partial<QcPlan> = {
      plan_no: form.plan_no.trim(),
      name: form.name.trim(),
      category: form.category,
      need_serial: form.need_serial,
      default_unit: form.default_unit,
      remark: form.remark,
      trigger_config: form.trigger_config,
      methods: form.methods,
      items: form.items,
    }
    if (form.guide_file) payload.guide_file = form.guide_file
    if (form.id) {
      await updatePlan(form.id, payload)
      ElMessage.success('已保存')
    } else {
      await createPlan(payload)
      ElMessage.success('已创建')
    }
    dialogVisible.value = false
    load()
  } catch (e: any) {
    const d = e?.response?.data
    const msg = d ? JSON.stringify(d, null, 0).slice(0, 200) : '保存失败'
    ElMessage.error(msg)
  } finally {
    saving.value = false
  }
}

async function toggle(row: QcPlan) {
  try {
    const res = await togglePlanStatus(row.id!)
    ElMessage.success(res.data.status === 'ENABLED' ? '已启用' : '已停用')
    load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || '操作失败')
  }
}

async function remove(row: QcPlan) {
  await ElMessageBox.confirm(`确认删除方案「${row.name}」？`, '提示', { type: 'warning' })
  await deletePlan(row.id!)
  ElMessage.success('已删除')
  load()
}

onMounted(async () => {
  load()
  try {
    const res = await listCategories()
    categories.value = res.data.records
  } catch {
    categories.value = []
  }
})
</script>

<style scoped>
.qms-trigger-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 4px 16px;
}
.qms-trigger-item {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 13px;
  color: #4a4a4a;
  cursor: pointer;
}
.qms-tag-gap {
  margin-right: 4px;
}
.qms-section {
  margin-top: 12px;
  border-top: 1px solid #ebeef5;
  padding-top: 10px;
}
.qms-section__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}
.qms-section__title {
  font-size: 13px;
  font-weight: 600;
  color: #303133;
}
.qms-section__hint {
  font-size: 12px;
  color: #989898;
}
.qms-upload-tip {
  font-size: 12px;
  color: #989898;
}
.qms-dialog-body {
  max-height: 66vh;
  overflow-y: auto;
  padding-right: 6px;
}
</style>