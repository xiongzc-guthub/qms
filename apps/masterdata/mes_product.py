"""MES 产品定义缓存。来源质量标志只存档，不驱动 QMS 检验。"""
import math

from django.core.exceptions import ValidationError
from django.db import models


MES_DEFINITION_SCHEMA = {
    "basic": {
        "status": "来源状态", "is_inventory": "存货", "is_sales": "销售", "is_production": "生产",
        "precision": "精度", "quality_grade": "质量等级", "abc_class": "ABC 类", "manufacturer": "厂家",
        "supplier": "供应商", "customer": "客户", "drawing_reference": "图纸引用",
        "stock_unit": "存货单位", "sales_unit": "销售单位", "production_unit": "生产单位", "base_unit": "基础单位",
        "serial_number_enabled": "是否使用序列号", "bom_completed": "BOM 完成", "process_completed": "工艺完成",
        "has_drawing": "有无图纸",
    },
    "physical": {
        "material": "材质", "length": "长", "length_unit": "长度单位", "width": "宽", "width_unit": "宽度单位",
        "height": "高", "height_unit": "高度单位", "weight": "重量", "weight_unit": "重量单位",
        "thickness": "厚度", "thickness_unit": "厚度单位", "mould_code": "模号", "mark_position": "标记位置",
        "mark_content": "字样",
    },
    "planning": {"participates_balance": "参与计划平衡", "transfer_quantity": "转交量"},
    "production": {
        "is_on_site_picking": "是否现场领料", "auto_split_card": "自动拆卡", "split_card_method": "拆卡方式",
        "allow_batch_merge": "合批", "require_cross_workshop_transfer": "跨车间必须移交",
        "task_lot_rule": "任务批号规则", "serial_number_rule": "序列号编码", "picking_method": "领料方式",
        "expense_category": "费用类别",
    },
    "inventory": {
        "safety_stock": "安全库存", "min_stock": "最小库存", "max_stock": "最大库存", "expiry_reminder": "到期提醒",
        "expiry_notice_days": "提前天数", "validity_period": "有效期", "require_expiry_on_receipt": "入库必填有效期",
        "work_order_allowance": "工单允许允差", "purchase_allowance": "采购允差", "lot_control": "批号控制", "boxing": "装箱",
        "default_warehouse": "默认库房", "default_bin": "默认库位", "box_type": "箱型", "box_quantity": "装箱数量",
        "package_on_receipt": "是否入库包装",
    },
    "quality": {
        "incoming_check": "入库检验", "shipment_check": "发货检验", "sales_return_check": "销售退货检验",
        "production_return_check": "生产退料检验", "excess_material_return_check": "超领退料检验",
    },
}

MES_INDEX_FIELDS = ("mes_source_id", "mes_category", "mes_model", "mes_source_type", "mes_color", "mes_size")


def validate_mes_definition(value):
    if not isinstance(value, dict):
        raise ValidationError("MES 产品定义必须按分组提供。")
    for group, fields in value.items():
        schema = MES_DEFINITION_SCHEMA.get(group)
        if schema is None or not isinstance(fields, dict):
            raise ValidationError("MES 产品定义包含未支持的分组或分组格式。")
        for key, item in fields.items():
            label = schema.get(key)
            if label is None:
                raise ValidationError("MES 产品定义包含未支持的字段。")
            if item is None:
                continue
            if type(item) not in (str, bool, int, float) or (type(item) is float and not math.isfinite(item)):
                raise ValidationError("MES 产品定义中的%(field)s必须为文本、数字、布尔值或空值。", params={"field": label})
            if isinstance(item, str) and (len(item) > 1024 or "\x00" in item):
                raise ValidationError("MES 产品定义中的%(field)s过长或含非法字符。", params={"field": label})


class MesProductDefinition(models.Model):
    mes_source_id = models.CharField(
        "MES 产品标识", max_length=128, unique=True, null=True, blank=True, default=None,
        db_comment="MES 产品稳定唯一标识，空表示无来源映射，不作为 QMS 物料主键",
    )
    mes_category = models.CharField(
        "MES 产品分类", max_length=255, blank=True, default="", db_comment="MES 来源产品分类，不等同于 QMS 分类树",
    )
    mes_model = models.CharField(
        "MES 型号", max_length=255, blank=True, default="", db_comment="MES 来源产品型号，与规格分别记录",
    )
    mes_source_type = models.CharField(
        "MES 来源类型", max_length=255, blank=True, default="", db_comment="MES 来源类型文本，不等同于 QMS 物料类型",
    )
    mes_color = models.CharField(
        "MES 颜色", max_length=255, blank=True, default="", db_comment="MES 来源颜色",
    )
    mes_size = models.CharField(
        "MES 尺寸", max_length=255, blank=True, default="", db_comment="MES 来源尺寸文本",
    )
    mes_definition = models.JSONField(
        "MES 分组定义", default=dict, blank=True, validators=[validate_mes_definition],
        db_comment="白名单字段分组的 MES 产品定义快照；不含财务价格，不作为 QMS 检验规则",
    )

    class Meta:
        abstract = True
