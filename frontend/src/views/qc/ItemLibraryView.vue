<template>
  <div class="qms-page">
    <!-- 工具栏：搜索条件 + 操作按钮，规格对齐参考站（58px 高、按钮 32px） -->
    <div class="qms-toolbar">
      <div class="qms-toolbar__left">
        <el-input
          v-model="query.keyword"
          placeholder="编码 / 名称 / 标准 / 工具"
          clearable
          style="width: 220px"
          @keyup.enter="search"
          @clear="search"
        />
        <el-select
          v-model="query.category"
          placeholder="项目分类"
          clearable
          filterable
          allow-create
          style="width: 130px"
          @change="search"
        >
          <el-option v-for="c in options.categories" :key="c" :label="c" :value="c" />
        </el-select>
        <el-select
          v-model="query.value_type"
          placeholder="数据类型"
          clearable
          style="width: 120px"
          @change="search"
        >
          <el-option v-for="t in options.value_types" :key="t.value" :label="t.label" :value="t.value" />
        </el-select>
        <el-select v-model="query.status" placeholder="状态" clearable style="width: 110px" @change="search">
          <el-option v-for="s in options.statuses" :key="s.value" :label="s.label" :value="s.value" />
        </el-select>
        <el-button type="primary" @click="search">查询</el-button>
        <el-button @click="resetQuery">重置</el-button>
      </div>
      <div class="qms-toolbar__right">
        <span class="qms-toolbar__hint">共 {{ total }} 条</span>
        <el-button type="primary" @click="openCreate">新增检验项目</el-button>
      </div>
    </div>

    <!-- 数据表格：单栏，不设左侧分类树；高度由外层 flex 决定，自适应撑满 -->
    <div class="qms-page__body">
      <el-table
      v-loading="loading"
      :data="rows"
      class="qms-table"
      border
      stripe
      height="100%"
    >
      <el-table-column prop="code" label="项目编码" width="130" />
      <el-table-column prop="name" label="检验项目" min-width="130" show-overflow-tooltip />
      <el-table-column prop="category" label="分类" width="100" show-overflow-tooltip>
        <template #default="{ row }">{{ row.category || '--' }}</template>
      </el-table-column>
      <el-table-column prop="standard" label="判定标准" min-width="220" show-overflow-tooltip />
      <el-table-column prop="tool" label="检验工具" width="120" show-overflow-tooltip>
        <template #default="{ row }">{{ row.tool || '--' }}</template>
      </el-table-column>
      <el-table-column label="数据类型" width="90" align="center">
        <template #default="{ row }">
          <el-tag size="small" type="info">{{ row.value_type_label }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="上下限" width="160" align="center">
        <template #default="{ row }">
          <span v-if="row.lower_limit !== null || row.upper_limit !== null">
            {{ fmtLimit(row.lower_limit) }} ~ {{ fmtLimit(row.upper_limit) }}
            <span v-if="row.unit" class="qms-unit">{{ row.unit }}</span>
          </span>
          <span v-else style="color: #c0c4cc">--</span>
        </template>
      </el-table-column>
      <el-table-column label="关键项" width="80" align="center">
        <template #default="{ row }">
          <el-tag v-if="row.is_key" size="small" type="danger">关键项</el-tag>
          <span v-else style="color: #c0c4cc">--</span>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="80" align="center">
        <template #default="{ row }">
          <el-tag :type="row.status === 'ENABLED' ? 'success' : 'info'" size="small">
            {{ row.status_label }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="160" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
          <el-button link type="primary" @click="toggle(row)">
            {{ row.status === 'ENABLED' ? '停用' : '启用' }}
          </el-button>
          <el-button link type="danger" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
      <template #empty>
        <div style="padding: 24px 0; color: #989898">
          暂无检验项目，点击右上角「新增检验项目」开始维护
        </div>
      </template>
      </el-table>
    </div>

    <!-- 分页：贴卡片底部 -->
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

    <!-- 编辑弹窗：800px 宽，标签右对齐 140px -->
    <el-dialog
      v-model="dialogVisible"
      :title="form.id ? '编辑检验项目' : '新增检验项目'"
      width="800px"
      top="6vh"
      :close-on-click-modal="false"
      destroy-on-close
    >
      <div class="qms-dialog-body">
        <el-form ref="formRef" :model="form" :rules="rules" label-width="140px" label-position="right">
          <div class="qms-form-group">标识信息</div>
          <el-form-item label="项目编码" prop="code">
            <el-input v-model="form.code" style="width: 260px" placeholder="自动生成，可修改">
              <template #append>
                <el-button v-if="!form.id" @click="regenCode">重新生成</el-button>
              </template>
            </el-input>
          </el-form-item>
          <el-form-item label="检验项目名称" prop="name">
            <el-input v-model="form.name" style="width: 460px" placeholder="如 外观、尺寸、透光率" />
          </el-form-item>
          <el-form-item label="项目分类">
            <el-select
              v-model="form.category"
              filterable
              allow-create
              default-first-option
              clearable
              style="width: 200px"
              placeholder="如 外观类"
            >
              <el-option v-for="c in options.categories" :key="c" :label="c" :value="c" />
            </el-select>
            <span class="qms-hint">分类可直接输入新值</span>
          </el-form-item>
          <el-form-item label="状态">
            <el-select v-model="form.status" style="width: 160px">
              <el-option v-for="s in options.statuses" :key="s.value" :label="s.label" :value="s.value" />
            </el-select>
          </el-form-item>

          <div class="qms-form-group">判定信息</div>
          <el-form-item label="判定标准" prop="standard">
            <el-input
              v-model="form.standard"
              type="textarea"
              :rows="2"
              style="width: 460px"
              placeholder="如 无划痕、公差±0.05mm"
            />
          </el-form-item>
          <el-form-item label="检验工具">
            <el-select
              v-model="form.tool"
              filterable
              allow-create
              default-first-option
              clearable
              style="width: 260px"
              placeholder="如 目视、千分尺"
            >
              <el-option v-for="t in options.tools" :key="t" :label="t" :value="t" />
            </el-select>
          </el-form-item>
          <el-form-item label="检验方法说明">
            <el-input
              v-model="form.method"
              type="textarea"
              :rows="3"
              style="width: 460px"
              placeholder="如 在 D65 光源下距 30cm 目视 10 秒，可空"
            />
          </el-form-item>
          <el-form-item label="数据类型" prop="value_type">
            <el-select v-model="form.value_type" style="width: 160px" @change="onValueTypeChange">
              <el-option v-for="t in options.value_types" :key="t.value" :label="t.label" :value="t.value" />
            </el-select>
            <span class="qms-hint">
              {{
                form.value_type === 'NUMERIC'
                  ? '录入时填数字，与上下限比较判合格'
                  : form.value_type === 'TEXT'
                    ? '录入时填文本，由人判断合格'
                    : '从候选值里选一项'
              }}
            </span>
          </el-form-item>
          <el-form-item label="下限" prop="lower_limit">
            <el-input-number
              v-model="form.lower_limit"
              :precision="6"
              :controls="false"
              :disabled="form.value_type !== 'NUMERIC'"
              style="width: 180px"
              placeholder="可空"
            />
          </el-form-item>
          <el-form-item label="上限" prop="upper_limit">
            <el-input-number
              v-model="form.upper_limit"
              :precision="6"
              :controls="false"
              :disabled="form.value_type !== 'NUMERIC'"
              style="width: 180px"
              placeholder="可空"
            />
          </el-form-item>
          <el-form-item label="单位">
            <el-select
              v-model="form.unit"
              filterable
              allow-create
              default-first-option
              clearable
              :disabled="form.value_type !== 'NUMERIC'"
              style="width: 160px"
              placeholder="如 mm、%"
            >
              <el-option v-for="u in options.units" :key="u" :label="u" :value="u" />
            </el-select>
            <span class="qms-hint">上下限对应的计量单位</span>
          </el-form-item>

          <div class="qms-form-group">其他</div>
          <el-form-item label="是否关键项">
            <el-switch v-model="form.is_key" />
            <span class="qms-hint">关键项不合格必须升级处理，不允许让步接收</span>
          </el-form-item>
          <el-form-item label="备注">
            <el-input v-model="form.remark" type="textarea" :rows="2" style="width: 460px" />
          </el-form-item>
        </el-form>
      </div>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { unwrapDetail } from '@/api/request'
import {
  STATUS_OPTIONS,
  VALUE_TYPE_OPTIONS,
  createQcItem,
  deleteQcItem,
  getQcItem,
  getQcItemOptions,
  listQcItems,
  nextQcItemCode,
  toggleQcItemStatus,
  updateQcItem,
  type QcItemLibrary,
  type QcItemOptions,
} from '@/api/qcItem'

const loading = ref(false)
const saving = ref(false)
const rows = ref<QcItemLibrary[]>([])
const total = ref(0)
const dialogVisible = ref(false)
const formRef = ref()

/** 下拉选项：接口取不到时用兜底值，保证页面仍可用 */
const options = reactive<QcItemOptions>({
  value_types: VALUE_TYPE_OPTIONS,
  statuses: STATUS_OPTIONS,
  categories: [],
  tools: [],
  units: [],
})

const query = reactive({
  keyword: '',
  category: '',
  value_type: '',
  status: '',
  page: 1,
  pageSize: 30,
})

const form = reactive<QcItemLibrary>(emptyItem())

/** 表单里上下限用数字控件，后端是 DecimalField，提交时统一转成字符串 */
function emptyItem(): QcItemLibrary {
  return {
    code: '',
    name: '',
    category: '',
    status: 'ENABLED',
    standard: '',
    tool: '',
    method: '',
    value_type: 'NUMERIC',
    upper_limit: null,
    lower_limit: null,
    unit: '',
    is_key: false,
    remark: '',
  }
}

const rules = {
  code: [
    { required: true, message: '请输入项目编码', trigger: 'blur' },
    {
      pattern: /^[A-Za-z0-9_-]+$/,
      message: '只能含字母、数字、下划线、中划线',
      trigger: 'blur',
    },
  ],
  name: [{ required: true, message: '请输入检验项目名称', trigger: 'blur' }],
  standard: [{ required: true, message: '请输入判定标准', trigger: 'blur' }],
  value_type: [{ required: true, message: '请选择数据类型', trigger: 'change' }],
  lower_limit: [{ validator: validateLimits, trigger: 'blur' }],
}

/** 数值型时下限不能大于上限，与后端校验保持一致，先在前端拦住减少一次往返 */
function validateLimits(_rule: unknown, _value: unknown, callback: (e?: Error) => void) {
  const low = form.lower_limit
  const high = form.upper_limit
  if (low !== null && low !== undefined && high !== null && high !== undefined && Number(low) > Number(high)) {
    callback(new Error('下限不能大于上限'))
    return
  }
  callback()
}

/** 上下限可能很长，空值显示 --，有值去掉多余的 0 */
function fmtLimit(v: string | number | null): string {
  if (v === null || v === undefined || v === '') return '--'
  const n = Number(v)
  if (Number.isNaN(n)) return String(v)
  return String(parseFloat(n.toFixed(6)))
}

async function load() {
  loading.value = true
  try {
    const params: Record<string, unknown> = { page: query.page, pageSize: query.pageSize }
    if (query.keyword) params.search = query.keyword
    if (query.category) params.category = query.category
    if (query.value_type) params.value_type = query.value_type
    if (query.status) params.status = query.status
    const res = await listQcItems(params)
    rows.value = res.data.records
    total.value = res.data.total
  } catch {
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
  query.category = ''
  query.value_type = ''
  query.status = ''
  search()
}

async function loadOptions() {
  try {
    const res = await getQcItemOptions()
    options.value_types = res.data.value_types
    options.statuses = res.data.statuses
    options.categories = res.data.categories
    options.tools = res.data.tools
    options.units = res.data.units
  } catch {
    // 用兜底值，不打断页面
  }
}

async function openCreate() {
  Object.assign(form, emptyItem())
  dialogVisible.value = true
  await regenCode()
}

async function regenCode() {
  try {
    const res = await nextQcItemCode()
    form.code = res.data.code
  } catch {
    // 取号失败不阻塞，用户可手填
  }
}

async function openEdit(row: QcItemLibrary) {
  try {
    // 详情接口返回裸实体，用 unwrapDetail 兼容有无 data 信封两种形状
    const detail = unwrapDetail<QcItemLibrary>(await getQcItem(row.id!))
    Object.assign(form, emptyItem(), detail)
    dialogVisible.value = true
  } catch {
    ElMessage.error('加载详情失败')
  }
}

/** 切成非数值类型时清空上下限与单位，避免后端拒收（后端要求非数值型不填上限） */
function onValueTypeChange(val: string) {
  if (val !== 'NUMERIC') {
    form.upper_limit = null
    form.lower_limit = null
    form.unit = ''
  }
}

function toNumberOrNull(v: string | number | null): number | null {
  if (v === null || v === undefined || v === '') return null
  const n = Number(v)
  return Number.isNaN(n) ? null : n
}

async function save() {
  await formRef.value?.validate()
  saving.value = true
  try {
    const payload: Partial<QcItemLibrary> = {
      code: form.code.trim(),
      name: form.name.trim(),
      category: form.category,
      status: form.status,
      standard: form.standard.trim(),
      tool: form.tool,
      method: form.method,
      value_type: form.value_type,
      upper_limit: form.value_type === 'NUMERIC' ? toNumberOrNull(form.upper_limit) : null,
      lower_limit: form.value_type === 'NUMERIC' ? toNumberOrNull(form.lower_limit) : null,
      unit: form.value_type === 'NUMERIC' ? form.unit : '',
      is_key: form.is_key,
      remark: form.remark,
    }
    if (form.id) {
      await updateQcItem(form.id, payload)
      ElMessage.success('已保存')
    } else {
      await createQcItem(payload)
      ElMessage.success('已创建')
    }
    dialogVisible.value = false
    load()
    loadOptions()
  } catch (e: any) {
    const d = e?.response?.data
    let msg = '保存失败'
    if (d && typeof d === 'object') {
      const first = Object.values(d)[0]
      msg = Array.isArray(first) ? String(first[0]) : String(first)
    }
    ElMessage.error(msg)
  } finally {
    saving.value = false
  }
}

async function toggle(row: QcItemLibrary) {
  try {
    const res = await toggleQcItemStatus(row.id!)
    ElMessage.success(res.data.status === 'ENABLED' ? '已启用' : '已停用')
    load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || '操作失败')
  }
}

async function remove(row: QcItemLibrary) {
  await ElMessageBox.confirm(`确认删除检验项目「${row.code} ${row.name}」？`, '提示', {
    type: 'warning',
  })
  try {
    await deleteQcItem(row.id!)
    ElMessage.success('已删除')
    load()
  } catch {
    ElMessage.error('删除失败，该项目可能已被引用')
  }
}

onMounted(async () => {
  load()
  await loadOptions()
})
</script>

<style scoped>
.qms-toolbar__left {
  display: flex;
  align-items: center;
  gap: 8px;
}
.qms-toolbar__hint {
  font-size: 12px;
  color: #989898;
}
.qms-unit {
  color: #989898;
  font-size: 12px;
  margin-left: 2px;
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
</style>
