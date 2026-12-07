<template>
  <div class="qms-page">
    <!-- 工具栏 -->
    <div class="qms-toolbar">
      <div class="qms-toolbar__left">
        <el-input
          v-model="query.keyword"
          placeholder="物料编码 / 名称 / 规格"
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
        <el-button type="primary" @click="openCreate">新增物料</el-button>
      </div>
    </div>

    <!-- 主体：左分类树 + 右列表 -->
    <div class="qms-split">
      <div class="qms-split__aside">
        <div class="qms-aside__title">物料分类</div>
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
              <span v-if="data.material_count" class="qms-tree-count">{{ data.material_count }}</span>
            </span>
          </template>
        </el-tree>
        <el-button link type="primary" style="margin-top: 8px" @click="clearCategory">显示全部</el-button>
      </div>

      <div class="qms-split__main">
        <el-table v-loading="loading" :data="rows" class="qms-table" border stripe height="100%">
          <el-table-column prop="code" label="物料编码" width="130" />
          <el-table-column prop="name" label="物料名称" min-width="170" show-overflow-tooltip />
          <el-table-column prop="material_type_label" label="类型" width="90" />
          <el-table-column prop="spec" label="规格型号" min-width="150" show-overflow-tooltip />
          <el-table-column prop="category_name" label="分类" min-width="160" show-overflow-tooltip />
          <el-table-column prop="unit" label="单位" width="70" align="center" />
          <el-table-column label="质量标记" width="170">
            <template #default="{ row }">
              <el-tag v-if="row.is_free_pass" size="small" type="info">免检</el-tag>
              <el-tag v-if="row.is_key_part" size="small" type="danger" class="qms-tag-gap">关键件</el-tag>
              <el-tag v-if="row.need_serial" size="small" type="warning" class="qms-tag-gap">序列号</el-tag>
              <span v-if="!row.is_free_pass && !row.is_key_part && !row.need_serial" style="color: #c0c4cc">--</span>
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
            <div style="padding: 24px 0; color: #989898">暂无物料，点击右上角「新增物料」开始维护</div>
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

    <!-- 物料编辑弹窗 -->
    <el-dialog
      v-model="dialogVisible"
      :title="form.id ? '编辑物料' : '新增物料'"
      width="800px"
      top="6vh"
      :close-on-click-modal="false"
      destroy-on-close
    >
      <div class="qms-dialog-body">
        <el-form ref="formRef" :model="form" :rules="rules" label-width="140px" label-position="right">
          <div class="qms-form-group">标识信息</div>
          <el-form-item label="物料编码" prop="code">
            <el-input v-model="form.code" style="width: 260px" placeholder="自动生成，可修改">
              <template #append>
                <el-button v-if="!form.id" @click="regenCode">重新生成</el-button>
              </template>
            </el-input>
          </el-form-item>
          <el-form-item label="物料名称" prop="name">
            <el-input v-model="form.name" style="width: 460px" placeholder="如 6 寸蓝宝石晶片" />
          </el-form-item>
          <el-form-item label="物料类型" prop="material_type">
            <el-select v-model="form.material_type" style="width: 260px" @change="onTypeChange">
              <el-option v-for="t in materialTypes" :key="t.value" :label="t.label" :value="t.value" />
            </el-select>
          </el-form-item>
          <el-form-item label="物料分类">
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
          <el-form-item label="规格型号">
            <el-input v-model="form.spec" style="width: 460px" placeholder="如 Φ150mm × 0.5mm" />
          </el-form-item>
          <el-form-item label="图号">
            <el-input v-model="form.drawing_no" style="width: 260px" placeholder="可空" />
          </el-form-item>
          <el-form-item label="品牌/厂牌">
            <el-input v-model="form.brand" style="width: 260px" placeholder="可空" />
          </el-form-item>

          <div class="qms-form-group">计量信息</div>
          <el-form-item label="基本单位">
            <el-select v-model="form.unit" filterable allow-create default-first-option style="width: 180px">
              <el-option v-for="u in units" :key="u" :label="u" :value="u" />
            </el-select>
          </el-form-item>
          <el-form-item label="单位换算">
            <el-input v-model="form.unit_convert" style="width: 320px" placeholder="如 1 卷 = 100 片，可空" />
          </el-form-item>
          <el-form-item label="净重(kg)">
            <el-input-number v-model="form.net_weight" :precision="6" :controls="false" style="width: 160px" />
          </el-form-item>
          <el-form-item label="毛重(kg)">
            <el-input-number v-model="form.gross_weight" :precision="6" :controls="false" style="width: 160px" />
          </el-form-item>

          <div class="qms-form-group">质量属性</div>
          <el-form-item label="是否免检">
            <el-switch v-model="form.is_free_pass" />
            <span class="qms-hint">开启后来料不开发检验单，直接入库</span>
          </el-form-item>
          <el-form-item label="是否关键件">
            <el-switch v-model="form.is_key_part" />
            <span class="qms-hint">关键件不合格须走升级处理</span>
          </el-form-item>
          <el-form-item label="是否需序列号">
            <el-switch v-model="form.need_serial" />
            <span class="qms-hint">检验时须录入单件序列号</span>
          </el-form-item>
          <el-form-item label="AQL 等级">
            <el-select v-model="form.aql_level" clearable allow-create filterable style="width: 180px" placeholder="可空">
              <el-option v-for="a in ['0.4', '0.65', '1.0', '1.5', '2.5', '4.0']" :key="a" :label="a" :value="a" />
            </el-select>
          </el-form-item>
          <el-form-item label="保质期天数">
            <el-input-number v-model="form.shelf_life_days" :min="0" style="width: 160px" />
            <span class="qms-hint">无保质期留空</span>
          </el-form-item>
          <el-form-item label="默认质检方案">
            <el-select v-model="form.default_plan" clearable filterable style="width: 320px" placeholder="可空">
              <el-option v-for="p in plans" :key="p.id" :label="`${p.plan_no} ${p.name}`" :value="p.id" />
            </el-select>
          </el-form-item>

          <div class="qms-form-group">管理信息</div>
          <el-form-item label="状态">
            <el-select v-model="form.status" style="width: 160px">
              <el-option v-for="s in STATUS_OPTIONS" :key="s.value" :label="s.label" :value="s.value" />
            </el-select>
          </el-form-item>
          <el-form-item label="生效日期">
            <el-date-picker v-model="form.effective_date" type="date" value-format="YYYY-MM-DD" style="width: 180px" />
          </el-form-item>
          <el-form-item label="失效日期">
            <el-date-picker v-model="form.expire_date" type="date" value-format="YYYY-MM-DD" style="width: 180px" />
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
import { listPlans, type QcPlan } from '@/api/qcPlan'

const loading = ref(false)
const saving = ref(false)
const rows = ref<Material[]>([])
const total = ref(0)
const treeData = ref<MaterialCategory[]>([])
const flatCategories = ref<MaterialCategory[]>([])
const materialTypes = ref(MATERIAL_TYPE_OPTIONS)
const units = ref<string[]>(['Pcs'])
const plans = ref<QcPlan[]>([])

const query = reactive({
  keyword: '',
  material_type: '',
  status: '',
  category_tree: null as number | null,
  page: 1,
  pageSize: 30,
})

const dialogVisible = ref(false)
const categoryVisible = ref(false)
const formRef = ref()
const treeRef = ref()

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

const form = reactive<Material>(emptyMaterial())

function emptyMaterial(): Material {
  return {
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
    if (query.category_tree) params.category_tree = query.category_tree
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
  query.category_tree = null
  treeRef.value?.setCurrentKey(null)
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

function onCategoryClick(data: MaterialCategory) {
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
    const detail = unwrapDetail<Material>(await getMaterial(row.id!))
    Object.assign(form, detail)
    dialogVisible.value = true
  } catch {
    ElMessage.error('读取详情失败')
  }
}

async function save() {
  await formRef.value?.validate()
  saving.value = true
  try {
    const payload = { ...form }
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
  try {
    const p = await listPlans({ pageSize: 100 })
    plans.value = p.data.records
  } catch {
    plans.value = []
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
.qms-tag-gap {
  margin-left: 4px;
}
.qms-dialog-body {
  max-height: 68vh;
  overflow-y: auto;
  padding-right: 6px;
}
</style>