<template>
  <div class="qms-page">
    <!-- 工具栏 -->
    <div class="qms-toolbar">
      <div class="qms-toolbar__left">
        <el-input
          v-model="query.keyword"
          placeholder="编码 / 名称 / 规格 / 型号 / 分类"
          clearable
          style="width: 210px"
          @keyup.enter="search"
          @clear="search"
        />
        <el-select v-model="query.material_type" placeholder="物料类型" clearable style="width: 130px" @change="search">
          <el-option v-for="t in materialTypes" :key="t.value" :label="t.label" :value="t.value" />
        </el-select>
        <el-select v-model="query.status" placeholder="状态" clearable style="width: 110px" @change="search">
          <el-option v-for="s in STATUS_OPTIONS" :key="s.value" :label="s.label" :value="s.value" />
        </el-select>
        <el-button type="primary" @click="search">查询</el-button>
        <el-button @click="resetQuery">重置</el-button>
      </div>
      <div class="qms-toolbar__right">
        <el-button @click="openCategoryDialog">分类管理</el-button>
        <el-button type="primary" @click="openCreate">新增产品</el-button>
      </div>
    </div>

    <div class="qms-split">
      <div class="qms-split__main">
        <el-table v-loading="loading" :data="rows" class="qms-table" border stripe height="100%">
          <el-table-column prop="code" label="产品编码" width="140" />
          <el-table-column prop="name" label="产品名称" min-width="200" show-overflow-tooltip />
          <el-table-column prop="spec" label="规格" min-width="135" show-overflow-tooltip />
          <el-table-column prop="mes_model" label="型号" min-width="110" show-overflow-tooltip />
          <el-table-column label="分类" min-width="120" show-overflow-tooltip>
            <template #default="{ row }">{{ productCategory(row) }}</template>
          </el-table-column>
          <el-table-column prop="unit" label="基础单位" width="95" align="center" />
          <el-table-column label="状态" width="80" align="center">
            <template #default="{ row }">
              <el-tag :type="row.status === 'ENABLED' ? 'success' : 'info'" size="small">
                {{ row.status_label }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="175" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="openMesDetail(row)">查看</el-button>
              <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
              <el-button link type="primary" @click="toggle(row)">
                {{ row.status === 'ENABLED' ? '停用' : '启用' }}
              </el-button>
              <el-button v-if="!row.mes_source_id" link type="danger" @click="remove(row)">删除</el-button>
            </template>
          </el-table-column>
          <template #empty>
            <div style="padding: 24px 0; color: #989898">暂无物料</div>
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

    <el-drawer v-model="mesVisible" title="产品定义" size="min(760px, 95vw)" destroy-on-close>
      <div v-loading="mesLoading" style="min-height: 140px">
        <el-alert v-if="mesError" title="读取产品定义失败" type="error" :closable="false" show-icon />
        <el-descriptions v-else-if="mesDetail" :column="2" size="small" border>
          <el-descriptions-item v-for="(value, label) in productValues(mesDetail)" :key="label" :label="label">
            {{ formatMesValue(value) }}
          </el-descriptions-item>
        </el-descriptions>
      </div>
    </el-drawer>

    <!-- 物料编辑弹窗 -->
    <el-dialog
      v-model="dialogVisible"
      :title="form.id ? '编辑产品' : '新增产品'"
      width="800px"
      top="6vh"
      :close-on-click-modal="false"
      destroy-on-close
    >
      <div class="qms-dialog-body">
        <el-form ref="formRef" :model="form" :rules="rules" label-width="140px" label-position="right">
          <div class="qms-form-group">标识信息</div>
          <el-form-item label="产品编码" prop="code">
            <el-input v-model="form.code" :readonly="Boolean(form.mes_source_id)" style="width: 260px" placeholder="自动生成，可修改">
              <template #append>
                <el-button v-if="!form.id" @click="regenCode">重新生成</el-button>
              </template>
            </el-input>
          </el-form-item>
          <el-form-item label="产品名称" prop="name">
            <el-input v-model="form.name" style="width: 460px" placeholder="如 6 寸蓝宝石晶片" />
          </el-form-item>
          <el-form-item label="物料类型" prop="material_type">
            <el-select v-model="form.material_type" style="width: 260px" @change="onTypeChange">
              <el-option v-for="t in materialTypes" :key="t.value" :label="t.label" :value="t.value" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="form.mes_source_id" label="分类">
            <span>{{ mesEditCategory || '—' }}</span>
          </el-form-item>
          <el-form-item v-else label="分类">
            <el-tree-select
              v-model="form.category"
              :data="treeData"
              :props="{ label: 'name', children: 'children' }"
              node-key="id"
              check-strictly
              clearable
              style="width: 320px"
              placeholder="请选择分类"
            />
          </el-form-item>
          <el-form-item label="规格">
            <el-input v-model="form.spec" style="width: 460px" placeholder="如 Φ150mm × 0.5mm" />
          </el-form-item>
          <el-form-item label="图号">
            <el-input v-model="form.drawing_no" style="width: 260px" placeholder="可空" />
          </el-form-item>
          <el-form-item label="基础单位">
            <el-select v-model="form.unit" filterable allow-create default-first-option style="width: 180px">
              <el-option v-for="u in units" :key="u" :label="u" :value="u" />
            </el-select>
          </el-form-item>
          <el-form-item label="状态">
            <el-select v-model="form.status" style="width: 160px">
              <el-option v-for="s in STATUS_OPTIONS" :key="s.value" :label="s.label" :value="s.value" />
            </el-select>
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

    <!-- 分类管理弹窗 -->
    <el-dialog v-model="categoryVisible" title="物料分类管理" width="800px" top="8vh">
      <div class="qms-dialog-body">
        <div style="margin-bottom: 8px">
          <el-input v-model="catForm.name" placeholder="分类名称" style="width: 150px" />
          <el-input v-model="catForm.code" placeholder="分类编码（自动，可改）" style="width: 167px" @input="catCodeRequest++" />
          <el-tree-select
            v-model="catForm.parent"
            :data="treeData"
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
          <el-table-column label="分类名称" min-width="200">
            <template #default="{ row }">
              <span :style="{ paddingLeft: (row.level - 1) * 16 + 'px' }">{{ row.name }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="path_name" label="完整路径" min-width="220" show-overflow-tooltip />
          <el-table-column prop="level" label="层级" width="70" align="center" />
          <el-table-column prop="material_count" label="物料数" width="80" align="center" />
          <el-table-column label="操作" width="120" align="center">
            <template #default="{ row }">
              <el-button link type="primary" @click="editCategory(row)">编辑</el-button>
              <el-button link type="danger" @click="removeCategory(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
      <template #footer>
        <el-button type="primary" @click="categoryVisible = false">完成</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { unwrapDetail } from '@/api/request'
import { suggestBusinessCode } from '@/api/businessCode'
import {
  MATERIAL_TYPE_OPTIONS,
  STATUS_OPTIONS,
  createCategory,
  createMaterial,
  deleteCategory,
  deleteMaterial,
  getCategoryTree,
  getMaterial,
  getMaterialOptions,
  listMaterials,
  nextMaterialCode,
  toggleMaterialStatus,
  updateCategory,
  updateMaterial,
  type Material,
  type MaterialCategory,
} from '@/api/masterdata'
import { MES_GROUPS, formatMesValue, type MesMaterial } from '@/api/material'

const loading = ref(false)
const saving = ref(false)
const rows = ref<MesMaterial[]>([])
const mesVisible = ref(false)
const mesLoading = ref(false)
const mesError = ref(false)
const mesDetail = ref<MesMaterial>()
const mesEditCategory = ref('')
let mesDetailRequest = 0

function productCategory(row: MesMaterial) {
  return row.mes_category || row.category_name || '—'
}

function productValues(detail: MesMaterial) {
  const fields = MES_GROUPS.find(group => group.key === 'basic')!.fields
  const basic = detail.mes_definition?.basic ?? {}
  const result: Record<string, Parameters<typeof formatMesValue>[0]> = {
    产品编码: detail.code, 产品名称: detail.name, 分类: productCategory(detail), 来源类型: detail.mes_source_type,
    规格: detail.spec, 型号: detail.mes_model, 图号: detail.drawing_no, 备注: detail.remark,
  }
  for (const [key, label] of Object.entries(fields)) {
    result[label] = key === 'base_unit' ? detail.unit : basic[key]
  }
  return result
}

async function openMesDetail(row: MesMaterial) {
  if (!row.id) return
  const request = ++mesDetailRequest
  mesVisible.value = true
  mesDetail.value = undefined
  mesError.value = false
  mesLoading.value = true
  try {
    const detail = unwrapDetail<MesMaterial>(await getMaterial(row.id))
    if (request === mesDetailRequest) mesDetail.value = detail
  } catch {
    if (request === mesDetailRequest) mesError.value = true
  } finally {
    if (request === mesDetailRequest) mesLoading.value = false
  }
}

const total = ref(0)
const treeData = ref<MaterialCategory[]>([])
const flatCategories = ref<MaterialCategory[]>([])
const materialTypes = ref(MATERIAL_TYPE_OPTIONS)
const units = ref<string[]>(['Pcs'])

const query = reactive({
  keyword: '',
  material_type: '',
  status: '',
  page: 1,
  pageSize: 30,
})

const dialogVisible = ref(false)
const categoryVisible = ref(false)
const formRef = ref()

const catForm = reactive({ id: null as number | null, name: '', code: '', parent: null as number | null })
let catCodeRequest = 0
async function suggestCategoryCode() {
  const request = ++catCodeRequest
  try {
    const code = await suggestBusinessCode('masterdata.categories')
    if (request === catCodeRequest && categoryVisible.value && !catForm.id) catForm.code = code
  } catch { /* 留空由保存接口生成 */ }
}
function openCategoryDialog() {
  categoryVisible.value = true
  resetCatForm()
}

const form = reactive<Material & { mes_source_id?: string | null }>(emptyMaterial())

function emptyMaterial(): Material & { mes_source_id?: string | null } {
  return {
    id: undefined,
    mes_source_id: null,
    code: '',
    name: '',
    material_type: 'RAW',
    spec: '',
    drawing_no: '',
    category: null,
    brand: '',
    unit: 'Pcs',
    unit_convert: '',
    net_weight: null,
    gross_weight: null,
    is_free_pass: false,
    is_key_part: false,
    need_serial: false,
    aql_level: '',
    shelf_life_days: null,
    default_plan: null,
    status: 'ENABLED',
    effective_date: null,
    expire_date: null,
    remark: '',
  }
}

const rules = {
  code: [
    { required: true, message: '请输入物料编码', trigger: 'blur' },
    { pattern: /^[A-Za-z0-9_\-.]+$/, message: '只能含字母、数字、下划线、中划线、小数点', trigger: 'blur' },
  ],
  name: [{ required: true, message: '请输入物料名称', trigger: 'blur' }],
  material_type: [{ required: true, message: '请选择物料类型', trigger: 'change' }],
}

async function load() {
  loading.value = true
  try {
    const params: Record<string, unknown> = { page: query.page, pageSize: query.pageSize }
    if (query.keyword) params.search = query.keyword
    if (query.material_type) params.material_type = query.material_type
    if (query.status) params.status = query.status
    const res = await listMaterials(params)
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
  query.material_type = ''
  query.status = ''
  search()
}

async function loadTree() {
  const res = await getCategoryTree()
  treeData.value = res.data
  flatCategories.value = flatten(res.data)
}

function flatten(nodes: MaterialCategory[], out: MaterialCategory[] = []): MaterialCategory[] {
  for (const n of nodes) {
    out.push(n)
    if (n.children?.length) flatten(n.children, out)
  }
  return out
}

async function openCreate() {
  Object.assign(form, emptyMaterial())
  dialogVisible.value = true
  await regenCode()
}

async function regenCode() {
  try {
    const res = await nextMaterialCode(form.material_type)
    form.code = res.data.code
  } catch {
    // 取号失败不阻塞，用户可手填
  }
}

async function onTypeChange(val: string) {
  // 只在新增时跟随类型换前缀，编辑时不改已有编码
  if (!form.id) await regenCode()
}

async function openEdit(row: Material) {
  try {
    // 详情接口返回裸实体，用 unwrapDetail 兼容有无 data 信封两种形状
    const { mes_source_id, mes_category, mes_model, mes_source_type, mes_color, mes_size, mes_definition, ...detail } =
      unwrapDetail<MesMaterial>(await getMaterial(row.id!))
    mesEditCategory.value = mes_category || detail.category_name || ''
    Object.assign(form, emptyMaterial(), detail, { mes_source_id })
    dialogVisible.value = true
  } catch {
    ElMessage.error('读取详情失败')
  }
}

async function save() {
  await formRef.value?.validate()
  saving.value = true
  try {
    const { code, name, material_type, spec, drawing_no, unit, status, remark } = form
    const payload = { code, name, material_type, spec, drawing_no, unit, status, remark,
      ...(form.mes_source_id ? {} : { category: form.category }) }
    if (form.id) {
      await updateMaterial(form.id, payload)
      ElMessage.success('已保存')
    } else {
      await createMaterial(payload)
      ElMessage.success('已创建')
    }
    dialogVisible.value = false
    load()
    loadTree()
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

async function toggle(row: Material) {
  try {
    const res = await toggleMaterialStatus(row.id!)
    ElMessage.success(res.data.status === 'ENABLED' ? '已启用' : '已停用')
    load()
  } catch {
    ElMessage.error('操作失败')
  }
}

async function remove(row: Material) {
  await ElMessageBox.confirm(`确认删除物料「${row.code} ${row.name}」？`, '提示', { type: 'warning' })
  try {
    await deleteMaterial(row.id!)
    ElMessage.success('已删除')
    load()
    loadTree()
  } catch (e: any) {
    ElMessage.error('删除失败，该物料可能已被引用')
  }
}

// ---- 分类管理 ----
function resetCatForm() {
  catForm.id = null
  catForm.name = ''
  catForm.code = ''
  catForm.parent = null
  if (categoryVisible.value) void suggestCategoryCode()
}

async function addCategory() {
  if (!catForm.name.trim()) {
    ElMessage.warning('请输入分类名称')
    return
  }
  try {
    if (catForm.id) {
      await updateCategory(catForm.id, { name: catForm.name.trim(), code: catForm.code.trim(), parent: catForm.parent })
      ElMessage.success('已保存')
    } else {
      await createCategory({ name: catForm.name.trim(), code: catForm.code.trim(), parent: catForm.parent, sort: 0, is_active: true })
      ElMessage.success('已新增')
    }
    resetCatForm()
    await loadTree()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.code?.[0] || e?.response?.data?.parent?.[0] || '操作失败')
  }
}

function editCategory(row: MaterialCategory) {
  catForm.id = row.id
  catCodeRequest++
  catForm.name = row.name
  catForm.code = row.code ?? ''
  catForm.parent = row.parent
}

async function removeCategory(row: MaterialCategory) {
  await ElMessageBox.confirm(`确认删除分类「${row.name}」？`, '提示', { type: 'warning' })
  try {
    await deleteCategory(row.id)
    ElMessage.success('已删除')
    await loadTree()
  } catch {
    ElMessage.error('删除失败，该分类下还有物料或子分类')
  }
}

onMounted(async () => {
  load()
  await loadTree()
  try {
    const opt = await getMaterialOptions()
    materialTypes.value = opt.data.material_types
    units.value = opt.data.units
  } catch {
    // 用默认值兜底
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
.qms-split__main {
  flex: 1;
  min-width: 0;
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
.qms-dialog-body {
  max-height: 68vh;
  overflow-y: auto;
  padding-right: 6px;
}
</style>