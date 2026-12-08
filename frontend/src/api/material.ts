import type { Material } from './masterdata'

type MesValue = string | number | boolean | null

type MesGroup = 'basic' | 'physical' | 'planning' | 'production' | 'inventory' | 'quality'

export type MesMaterial = Material & {
  mes_source_id?: string | null
  mes_category?: string
  mes_model?: string
  mes_source_type?: string
  mes_color?: string
  mes_size?: string
  mes_definition?: Partial<Record<MesGroup, Record<string, MesValue>>>
}

export const MES_GROUPS: { key: MesGroup; label: string; fields: Record<string, string> }[] = [
  { key: 'basic', label: '基础', fields: {
    status: '来源状态', is_inventory: '存货', is_sales: '销售', is_production: '生产', stock_unit: '存货单位',
    sales_unit: '销售单位', production_unit: '生产单位', base_unit: '基础单位', precision: '精度',
    quality_grade: '质量等级', abc_class: 'ABC 类', manufacturer: '厂家', supplier: '供应商', customer: '客户',
    serial_number_enabled: '是否使用序列号', bom_completed: 'BOM 完成', process_completed: '工艺完成',
    has_drawing: '有无图纸', drawing_reference: '图纸引用',
  } },
  { key: 'physical', label: '物理', fields: {
    material: '材质', length: '长', length_unit: '长度单位', width: '宽', width_unit: '宽度单位',
    height: '高', height_unit: '高度单位', weight: '重量', weight_unit: '重量单位', thickness: '厚度',
    thickness_unit: '厚度单位', mould_code: '模号', mark_position: '标记位置', mark_content: '字样',
  } },
  { key: 'planning', label: '计划', fields: { participates_balance: '参与计划平衡', transfer_quantity: '转交量' } },
  { key: 'production', label: '生产', fields: {
    is_on_site_picking: '是否现场领料', auto_split_card: '自动拆卡', split_card_method: '拆卡方式',
    allow_batch_merge: '合批', require_cross_workshop_transfer: '跨车间必须移交', task_lot_rule: '任务批号规则',
    serial_number_rule: '序列号编码', picking_method: '领料方式', expense_category: '费用类别',
  } },
  { key: 'inventory', label: '库存', fields: {
    safety_stock: '安全库存', min_stock: '最小库存', max_stock: '最大库存', expiry_reminder: '到期提醒',
    expiry_notice_days: '提前天数', validity_period: '有效期', require_expiry_on_receipt: '入库必填有效期',
    work_order_allowance: '工单允许允差', purchase_allowance: '采购允差', lot_control: '批号控制', boxing: '装箱',
    default_warehouse: '默认库房', default_bin: '默认库位', box_type: '箱型', box_quantity: '装箱数量',
    package_on_receipt: '是否入库包装',
  } },
  { key: 'quality', label: '质量（MES 来源）', fields: {
    incoming_check: '入库检验', shipment_check: '发货检验', sales_return_check: '销售退货检验',
    production_return_check: '生产退料检验', excess_material_return_check: '超领退料检验',
  } },
]

export function formatMesValue(value: MesValue | undefined): string {
  if (value == null || value === '') return '—'
  if (typeof value === 'boolean') return value ? '是' : '否'
  return String(value)
}
