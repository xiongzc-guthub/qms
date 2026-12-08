"""共享待取样来源，以及各专用检验类型的本地登记及类别配置。"""
from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Length, Trim
from django.db.models.lookups import Exact, GreaterThan

# 执行模型使用字符串关系指向来源表，随应用模型一起注册。
from .execution_models import (
    ProcessExecutionOrder, ProcessExecutionResult, ProcessExecutionResultAudit, ProcessExecutionSample,
)


class ProcessSamplingItem(models.Model):
    class InspectionType(models.TextChoices):
        PROCESS = "PROCESS", "过程检"
        LAST_PIECE = "LAST_PIECE", "末件检"
        FINISHED_RECEIPT = "FINISHED_RECEIPT", "完工入库检"
        SHIPMENT = "SHIPMENT", "发货检"
        TRANSFER = "TRANSFER", "移库检"
        SALES_RETURN = "SALES_RETURN", "销售退货检"
        PRODUCTION_RETURN = "PRODUCTION_RETURN", "生产退料检"

    id = models.BigAutoField("本地编号", primary_key=True, db_comment="QMS 待取样记录主键，不是 MES 行编号")
    inspection_type = models.CharField(
        "检验类型", max_length=17, choices=InspectionType.choices,
        db_comment="检验类型：过程检、末件检、完工入库检、发货检、移库检、销售退货检或生产退料检",
    )
    source_row_id = models.CharField(
        "来源行编号", max_length=64,
        db_comment="过程和末件为 MES 待检行 ID，完工入库、发货、移库、销售退货和生产退料为内部登记标识；与检验类型唯一",
    )
    task_card_id = models.CharField("任务卡编号", max_length=64, db_comment="MES 任务卡 ID，不作为去重键")
    work_order_id = models.CharField("工单编号", max_length=64, db_comment="MES 工单 ID")
    process_id = models.CharField("工序编号", max_length=64, db_comment="MES 工序 ID")
    task_card_no = models.CharField("任务卡号", max_length=128, blank=True, db_comment="MES 待检行给出的视图任务卡号")
    shop_task_no = models.CharField("车间任务号", max_length=128, blank=True, db_comment="MES 待检行给出的车间任务号")
    product_code = models.CharField("产品编码", max_length=128, blank=True, db_comment="MES 待检行给出的产品编码")
    product_name = models.CharField("产品名称", max_length=255, blank=True, db_comment="MES 待检行给出的产品名称")
    product_spec = models.CharField("产品规格", max_length=512, blank=True, db_comment="MES 待检行给出的产品规格")
    process_code = models.CharField("工序编码", max_length=128, blank=True, db_comment="MES 待检行给出的工序编码")
    process_name = models.CharField("工序名称", max_length=255, blank=True, db_comment="MES 待检行给出的工序名称")
    source_created_at = models.CharField(
        "来源创建时间", max_length=64, blank=True, db_comment="MES 待检行的创建时间文本；不推断时区或填补缺失值",
    )
    imported_at = models.DateTimeField("导入时间", auto_now_add=True, db_comment="QMS 首次写入该待取样记录的时间")

    class Meta:
        verbose_name = "检验待取样记录"
        verbose_name_plural = verbose_name
        db_table_comment = "共享待取样来源：过程和末件为 MES 离线快照；完工入库、发货、移库、销售退货和生产退料详情分别存独立本地登记表"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["inspection_type", "source_row_id"], name="qc_order_sampling_source_uniq"),
            models.CheckConstraint(
                condition=models.Q(inspection_type__in=[
                    "PROCESS", "LAST_PIECE", "FINISHED_RECEIPT", "SHIPMENT", "TRANSFER", "SALES_RETURN",
                    "PRODUCTION_RETURN",
                ]),
                name="qc_order_sampling_valid_type",
            ),
            models.CheckConstraint(
                condition=~models.Q(inspection_type="FINISHED_RECEIPT") | models.Q(
                    task_card_id="", work_order_id="", process_id="", task_card_no="", shop_task_no="",
                    process_code="", process_name="", source_created_at="",
                ),
                name="qc_finished_no_mes_fields",
            ),
            models.CheckConstraint(
                condition=~models.Q(inspection_type="SHIPMENT") | models.Q(
                    task_card_id="", work_order_id="", process_id="", task_card_no="", shop_task_no="",
                    process_code="", process_name="", source_created_at="",
                ),
                name="qc_shipment_no_mes_fields",
            ),
            models.CheckConstraint(
                condition=~models.Q(inspection_type="TRANSFER") | models.Q(
                    task_card_id="", work_order_id="", process_id="", task_card_no="", shop_task_no="",
                    process_code="", process_name="", source_created_at="",
                ),
                name="qc_transfer_no_mes_fields",
            ),
            models.CheckConstraint(
                condition=~models.Q(inspection_type="SALES_RETURN") | models.Q(
                    task_card_id="", work_order_id="", process_id="", task_card_no="", shop_task_no="",
                    process_code="", process_name="", source_created_at="",
                ),
                name="qc_sales_return_no_mes_fields",
            ),
            models.CheckConstraint(
                condition=~models.Q(inspection_type="PRODUCTION_RETURN") | models.Q(
                    task_card_id="", work_order_id="", process_id="", task_card_no="", shop_task_no="",
                    process_code="", process_name="", source_created_at="",
                ),
                name="qc_production_return_no_mes_fields",
            ),
        ]


class LastPieceCategory(models.Model):
    inspection_category = models.OneToOneField(
        'qc_config.InspectionCategory', verbose_name='检验类别', on_delete=models.PROTECT,
        primary_key=True, related_name='last_piece_assignment',
        db_comment='显式专用于末件检的公共检验类别主键，不再用于过程检取样',
    )

    class Meta:
        verbose_name = '末件检类别授权'
        verbose_name_plural = verbose_name
        db_table_comment = '末件检类别白名单；未分配的既有启用类别仍归过程检，不按类别名称或编码推断'


class FinishedReceiptRegistration(models.Model):
    source = models.OneToOneField(
        ProcessSamplingItem, verbose_name='待取样来源', on_delete=models.PROTECT,
        primary_key=True, related_name='finished_receipt', db_comment='与完工检本地待取样记录一对一，不使用 MES 业务主键',
    )
    document_no = models.CharField('完工单号', max_length=128, db_comment='本地登记的完工单据编号，与行号及批号构成去重键')
    line_no = models.CharField('完工单行号', max_length=64, db_comment='完工单据行标识，以文本保存以保留前导零')
    lot_no = models.CharField('批号', max_length=128, db_comment='当前送检的完工批次号')
    material = models.ForeignKey(
        'masterdata.Material', verbose_name='送检产品', on_delete=models.PROTECT,
        related_name='+', db_comment='登记时从已启用的本地产品定义中选取；来源头保留产品信息快照',
    )
    submitted_quantity = models.DecimalField(
        '登记送检量', max_digits=18, decimal_places=6, db_comment='登记人填报的正数送检量，确认取样时不得改写',
    )
    unit = models.CharField('登记送检单位', max_length=32, db_comment='登记人确认的送检量计量单位')
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name='登记人', on_delete=models.PROTECT,
        related_name='+', db_comment='负责完工送检登记的 QMS 用户',
    )
    registered_at = models.DateTimeField('登记时间', auto_now_add=True, db_comment='完工送检登记确认时间')

    class Meta:
        verbose_name = '完工送检登记'
        verbose_name_plural = verbose_name
        db_table_comment = '仅 QMS 手工登记的完工送检事实，不创建 MES 工单、任务卡、入库或放行记录'
        constraints = [
            models.UniqueConstraint(fields=['document_no', 'line_no', 'lot_no'], name='qc_finished_doc_line_lot_uniq'),
            models.CheckConstraint(
                condition=(~models.Q(document_no='') & ~models.Q(line_no='') & ~models.Q(lot_no='')
                           & ~models.Q(unit='') & models.Q(submitted_quantity__gt=0)),
                name='qc_finished_registration_valid',
            ),
        ]


class FinishedReceiptCategory(models.Model):
    inspection_category = models.OneToOneField(
        'qc_config.InspectionCategory', verbose_name='检验类别', on_delete=models.PROTECT,
        primary_key=True, related_name='finished_receipt_assignment',
        db_comment='显式专用于完工入库检的公共检验类别主键，与过程检及末件检互斥',
    )

    class Meta:
        verbose_name = '完工入库检类别授权'
        verbose_name_plural = verbose_name
        db_table_comment = '完工入库检类别白名单；由管理员明确分配，不按类别名称或编码推断'


class ShipmentRegistration(models.Model):
    source = models.OneToOneField(
        ProcessSamplingItem, verbose_name='待取样来源', on_delete=models.PROTECT,
        primary_key=True, related_name='shipment', db_comment='与发货检本地待取样记录一对一，不使用 MES 主键',
    )
    document_no = models.CharField('发货单号', max_length=128, db_comment='本地登记的发货单据编号，与行号及批号构成去重键')
    line_no = models.CharField('发货单行号', max_length=64, db_comment='发货单据行标识，以文本保存以保留前导零')
    lot_no = models.CharField('批号', max_length=128, db_comment='发货单明细本次送检的产品批号')
    material = models.ForeignKey(
        'masterdata.Material', verbose_name='送检产品', on_delete=models.PROTECT,
        related_name='+', db_comment='登记时从已启用的本地产品定义中选取；来源头保留产品信息快照',
    )
    submitted_quantity = models.DecimalField(
        '登记送检量', max_digits=18, decimal_places=6, db_comment='登记人填报的正数送检量，确认取样时不得改写',
    )
    unit = models.CharField('登记送检单位', max_length=32, db_comment='登记人确认的送检量计量单位')
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name='登记人', on_delete=models.PROTECT,
        related_name='+', db_comment='负责发货送检登记的 QMS 用户',
    )
    registered_at = models.DateTimeField('登记时间', auto_now_add=True, db_comment='发货送检登记确认时间')

    class Meta:
        verbose_name = '发货送检登记'
        verbose_name_plural = verbose_name
        db_table_comment = '仅 QMS 手工登记的发货单明细批次送检事实，不创建 MES 发货单或整单放行记录'
        constraints = [
            models.UniqueConstraint(fields=['document_no', 'line_no', 'lot_no'], name='qc_shipment_doc_line_lot_uniq'),
            models.CheckConstraint(
                condition=(~models.Q(document_no='') & ~models.Q(line_no='') & ~models.Q(lot_no='')
                           & ~models.Q(unit='') & models.Q(submitted_quantity__gt=0)),
                name='qc_shipment_registration_valid',
            ),
        ]


class ShipmentCategory(models.Model):
    inspection_category = models.OneToOneField(
        'qc_config.InspectionCategory', verbose_name='检验类别', on_delete=models.PROTECT,
        primary_key=True, related_name='shipment_assignment',
        db_comment='显式专用于发货检的公共检验类别主键，与过程检、末件检和完工入库检互斥',
    )

    class Meta:
        verbose_name = '发货检类别授权'
        verbose_name_plural = verbose_name
        db_table_comment = '发货检类别白名单；由管理员明确分配，不按类别名称或编码推断'


class TransferRegistration(models.Model):
    source = models.OneToOneField(
        ProcessSamplingItem, verbose_name='待取样来源', on_delete=models.PROTECT,
        primary_key=True, related_name='transfer', db_comment='与移库检本地待取样记录一对一，不使用 MES 主键',
    )
    document_no = models.CharField('移库单号', max_length=128, db_comment='手工登记的移库单号，与行号、批号构成去重键')
    line_no = models.CharField('移库单行号', max_length=64, db_comment='移库单据行标识，以文本保存以保留前导零')
    lot_no = models.CharField('批号', max_length=128, db_comment='移库单明细本次送检的产品批号')
    from_warehouse = models.CharField('移出库房', max_length=128, db_comment='手工填写的移出库房文本，去除首尾空白')
    to_warehouse = models.CharField('移入库房', max_length=128, db_comment='手工填写的移入库房文本，去除首尾空白且不同于移出库房')
    material = models.ForeignKey(
        'masterdata.Material', verbose_name='送检产品', on_delete=models.PROTECT,
        related_name='+', db_comment='登记时从已启用的本地产品定义中选取；来源头保留产品信息快照',
    )
    submitted_quantity = models.DecimalField(
        '登记送检量', max_digits=18, decimal_places=6, db_comment='登记人填报的正数送检量，确认取样时不得改写',
    )
    unit = models.CharField('登记送检单位', max_length=32, db_comment='登记人确认的送检量计量单位')
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name='登记人', on_delete=models.PROTECT,
        related_name='+', db_comment='负责移库送检登记的 QMS 用户',
    )
    registered_at = models.DateTimeField('登记时间', auto_now_add=True, db_comment='移库送检登记确认时间')

    class Meta:
        verbose_name = '移库送检登记'
        verbose_name_plural = verbose_name
        db_table_comment = '仅记录本地移库单明细批次送检事实，不移转库存、不放行、不操作 MES'
        constraints = [
            models.UniqueConstraint(fields=['document_no', 'line_no', 'lot_no'], name='qc_transfer_doc_line_lot_uniq'),
            models.CheckConstraint(
                condition=(~Q(document_no='') & ~Q(line_no='') & ~Q(lot_no='')
                           & ~Q(unit='') & Q(submitted_quantity__gt=0)),
                name='qc_transfer_registration_valid',
            ),
            models.CheckConstraint(
                condition=(GreaterThan(Length(Trim('from_warehouse')), 0)
                           & GreaterThan(Length(Trim('to_warehouse')), 0)
                           & Exact(F('from_warehouse'), Trim('from_warehouse'))
                           & Exact(F('to_warehouse'), Trim('to_warehouse'))
                           & ~Q(from_warehouse=F('to_warehouse'))),
                name='qc_transfer_warehouses_valid',
            ),
        ]


class TransferCategory(models.Model):
    inspection_category = models.OneToOneField(
        'qc_config.InspectionCategory', verbose_name='检验类别', on_delete=models.PROTECT,
        primary_key=True, related_name='transfer_assignment',
        db_comment='显式专用于移库检的公共检验类别主键，与其他检验类型互斥',
    )

    class Meta:
        verbose_name = '移库检类别授权'
        verbose_name_plural = verbose_name
        db_table_comment = '移库检类别白名单；由管理员明确分配，不按类别名称或编码推断'


class SalesReturnRegistration(models.Model):
    source = models.OneToOneField(
        ProcessSamplingItem, verbose_name='待取样来源', on_delete=models.PROTECT,
        primary_key=True, related_name='sales_return', db_comment='与销售退货检本地待取样记录一对一，不使用 MES 主键',
    )
    document_no = models.CharField('销售退货单号', max_length=128, db_comment='手工登记的销售退货单号，与行号、批号构成去重键')
    line_no = models.CharField('销售退货单行号', max_length=64, db_comment='销售退货单据行标识，以文本保存以保留前导零')
    lot_no = models.CharField('批号', max_length=128, db_comment='销售退货单明细本次送检的产品批号')
    sales_order_no = models.CharField(
        '原销售订单号', max_length=128, db_comment='手工填报并去除首尾空白的原销售订单编号，仅作追溯，不参与去重',
    )
    material = models.ForeignKey(
        'masterdata.Material', verbose_name='送检产品', on_delete=models.PROTECT,
        related_name='+', db_comment='登记时从已启用的本地产品定义中选取；来源头保留产品信息快照',
    )
    submitted_quantity = models.DecimalField(
        '登记送检量', max_digits=18, decimal_places=6, db_comment='登记人填报的正数送检量，确认取样时不得改写',
    )
    unit = models.CharField('登记送检单位', max_length=32, db_comment='登记人确认的送检量计量单位')
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name='登记人', on_delete=models.PROTECT,
        related_name='+', db_comment='负责销售退货送检登记的 QMS 用户',
    )
    registered_at = models.DateTimeField('登记时间', auto_now_add=True, db_comment='销售退货送检登记确认时间')

    class Meta:
        verbose_name = '销售退货送检登记'
        verbose_name_plural = verbose_name
        db_table_comment = '仅记录本地销售退货单明细批次送检事实，不收货入库、不更改库存或销售订单、不操作 MES'
        constraints = [
            models.UniqueConstraint(fields=['document_no', 'line_no', 'lot_no'], name='qc_sales_return_doc_line_lot_uniq'),
            models.CheckConstraint(
                condition=(~Q(document_no='') & ~Q(line_no='') & ~Q(lot_no='')
                           & ~Q(unit='') & Q(submitted_quantity__gt=0)),
                name='qc_sales_return_registration_valid',
            ),
            models.CheckConstraint(
                condition=(GreaterThan(Length(Trim('sales_order_no')), 0)
                           & Exact(F('sales_order_no'), Trim('sales_order_no'))),
                name='qc_sales_return_order_no_valid',
            ),
        ]


class SalesReturnCategory(models.Model):
    inspection_category = models.OneToOneField(
        'qc_config.InspectionCategory', verbose_name='检验类别', on_delete=models.PROTECT,
        primary_key=True, related_name='sales_return_assignment',
        db_comment='显式专用于销售退货检的公共检验类别主键，与其他检验类型互斥',
    )

    class Meta:
        verbose_name = '销售退货检类别授权'
        verbose_name_plural = verbose_name
        db_table_comment = '销售退货检类别白名单；由管理员明确分配，不按类别名称或编码推断'


class ProductionReturnRegistration(models.Model):
    source = models.OneToOneField(
        ProcessSamplingItem, verbose_name='待取样来源', on_delete=models.PROTECT,
        primary_key=True, related_name='production_return', db_comment='与生产退料检本地待取样记录一对一，不使用 MES 主键',
    )
    document_no = models.CharField('生产退料单号', max_length=128, db_comment='手工登记的生产退料单号，与行号、批号构成去重键')
    line_no = models.CharField('生产退料单行号', max_length=64, db_comment='生产退料单据行标识，以文本保存以保留前导零')
    lot_no = models.CharField('批号', max_length=128, db_comment='生产退料单明细本次送检的产品批号')
    shop_task_no = models.CharField(
        '车间任务号', max_length=128, db_comment='手工填报并去除首尾空白的车间任务号快照，仅作追溯，不参与去重或关联 MES',
    )
    material = models.ForeignKey(
        'masterdata.Material', verbose_name='送检产品', on_delete=models.PROTECT,
        related_name='+', db_comment='登记时从已启用的本地产品定义中选取；来源头保留产品信息快照',
    )
    submitted_quantity = models.DecimalField(
        '登记送检量', max_digits=18, decimal_places=6, db_comment='登记人填报的正数送检量，确认取样时不得改写',
    )
    unit = models.CharField('登记送检单位', max_length=32, db_comment='登记人确认的送检量计量单位')
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name='登记人', on_delete=models.PROTECT,
        related_name='+', db_comment='负责生产退料送检登记的 QMS 用户',
    )
    registered_at = models.DateTimeField('登记时间', auto_now_add=True, db_comment='生产退料送检登记确认时间')

    class Meta:
        verbose_name = '生产退料送检登记'
        verbose_name_plural = verbose_name
        db_table_comment = '仅记录本地生产退料单明细批次送检事实，不收料入库、不更改库存、不操作 MES'
        constraints = [
            models.UniqueConstraint(fields=['document_no', 'line_no', 'lot_no'], name='qc_production_return_doc_line_lot_uniq'),
            models.CheckConstraint(
                condition=(~Q(document_no='') & ~Q(line_no='') & ~Q(lot_no='')
                           & ~Q(unit='') & Q(submitted_quantity__gt=0)),
                name='qc_production_return_registration_valid',
            ),
            models.CheckConstraint(
                condition=(GreaterThan(Length(Trim('shop_task_no')), 0)
                           & Exact(F('shop_task_no'), Trim('shop_task_no'))),
                name='qc_production_return_task_no_valid',
            ),
        ]


class ProductionReturnCategory(models.Model):
    inspection_category = models.OneToOneField(
        'qc_config.InspectionCategory', verbose_name='检验类别', on_delete=models.PROTECT,
        primary_key=True, related_name='production_return_assignment',
        db_comment='显式专用于生产退料检的公共检验类别主键，与其他检验类型互斥',
    )

    class Meta:
        verbose_name = '生产退料检类别授权'
        verbose_name_plural = verbose_name
        db_table_comment = '生产退料检类别白名单；由管理员明确分配，不按类别名称或编码推断'


# 来源元数据由不同表持有；执行服务仅按照来源类型解析对应的一对一关系。
MANUAL_SOURCE_RELATIONS = {
    ProcessSamplingItem.InspectionType.FINISHED_RECEIPT: 'finished_receipt',
    ProcessSamplingItem.InspectionType.SHIPMENT: 'shipment',
    ProcessSamplingItem.InspectionType.TRANSFER: 'transfer',
    ProcessSamplingItem.InspectionType.SALES_RETURN: 'sales_return',
    ProcessSamplingItem.InspectionType.PRODUCTION_RETURN: 'production_return',
}
