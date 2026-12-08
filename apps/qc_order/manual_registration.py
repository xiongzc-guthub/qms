"""QMS 本地送检登记：按固定类型创建来源与业务明细，不访问 MES。"""
from dataclasses import dataclass
from uuid import uuid4

from django.db import IntegrityError, transaction

from apps.masterdata.models import Material

from .execution_services import ProcessExecutionError, _actor_required, _submitted_quantity, _text, _valid_id
from .models import (
    FinishedReceiptRegistration, ProcessSamplingItem, ProductionReturnRegistration, SalesReturnRegistration,
    ShipmentRegistration, TransferRegistration,
)


@dataclass(frozen=True)
class ManualRegistrationKind:
    inspection_type: ProcessSamplingItem.InspectionType
    model: type
    document_label: str
    registration_label: str


FINISHED_RECEIPT = ManualRegistrationKind(
    ProcessSamplingItem.InspectionType.FINISHED_RECEIPT, FinishedReceiptRegistration, '完工单', '完工送检',
)
SHIPMENT = ManualRegistrationKind(
    ProcessSamplingItem.InspectionType.SHIPMENT, ShipmentRegistration, '发货单', '发货送检',
)
TRANSFER = ManualRegistrationKind(
    ProcessSamplingItem.InspectionType.TRANSFER, TransferRegistration, '移库单', '移库送检',
)
SALES_RETURN = ManualRegistrationKind(
    ProcessSamplingItem.InspectionType.SALES_RETURN, SalesReturnRegistration, '销售退货单', '销售退货送检',
)
PRODUCTION_RETURN = ManualRegistrationKind(
    ProcessSamplingItem.InspectionType.PRODUCTION_RETURN, ProductionReturnRegistration, '生产退料单', '生产退料送检',
)


def register_manual(*, kind, document_no, line_no, lot_no, material_id, submitted_quantity, unit, actor,
                    from_warehouse=None, to_warehouse=None, sales_order_no=None, shop_task_no=None, new_key=uuid4):
    _actor_required(actor)
    identity = {
        'document_no': _text(document_no, maximum=128, label=f'{kind.document_label}号', code='invalid_document_no'),
        'line_no': _text(line_no, maximum=64, label=f'{kind.document_label}行号', code='invalid_line_no'),
        'lot_no': _text(lot_no, maximum=128, label='批号', code='invalid_lot_no'),
    }
    details = {}
    if kind.inspection_type == ProcessSamplingItem.InspectionType.TRANSFER:
        details = {
            'from_warehouse': _text(from_warehouse, maximum=128, label='移出库房', code='invalid_from_warehouse'),
            'to_warehouse': _text(to_warehouse, maximum=128, label='移入库房', code='invalid_to_warehouse'),
        }
        if details['from_warehouse'] == details['to_warehouse']:
            raise ProcessExecutionError('移出库房和移入库房不能相同', code='same_warehouse')
    elif kind.inspection_type == ProcessSamplingItem.InspectionType.SALES_RETURN:
        details['sales_order_no'] = _text(
            sales_order_no, maximum=128, label='原销售订单号', code='invalid_sales_order_no',
        )
    elif kind.inspection_type == ProcessSamplingItem.InspectionType.PRODUCTION_RETURN:
        details['shop_task_no'] = _text(
            shop_task_no, maximum=128, label='车间任务号', code='invalid_shop_task_no',
        )
    quantity = _submitted_quantity(submitted_quantity)
    unit = _text(unit, maximum=32, label='送检单位', code='invalid_unit')
    if not _valid_id(material_id):
        raise ProcessExecutionError('请选择已启用的本地产品', code='invalid_material')

    try:
        with transaction.atomic():
            material = Material.objects.select_for_update().filter(pk=material_id, status='ENABLED').first()
            if material is None:
                raise ProcessExecutionError('请选择已启用的本地产品', code='invalid_material')
            # 本地标识不代表业务单号。唯一索引发现内部标识冲突时重试，不链接到另一张登记。
            for _ in range(3):
                source, created = ProcessSamplingItem.objects.get_or_create(
                    inspection_type=kind.inspection_type,
                    source_row_id=f'local:{new_key().hex}',
                    defaults={
                        'product_code': material.code, 'product_name': material.name, 'product_spec': material.spec,
                    },
                )
                if created:
                    break
            else:
                raise ProcessExecutionError('暂时无法生成新的本地登记标识，请重试', code='source_key_collision')
            # 同一类型内的数据库唯一约束仲裁并发；失败时一起回滚刚写入的来源头。
            return kind.model.objects.create(
                source=source, material=material, submitted_quantity=quantity, unit=unit, registered_by=actor,
                **identity, **details,
            )
    except IntegrityError as exc:
        if kind.model.objects.filter(**identity).exists():
            raise ProcessExecutionError(
                f'该{kind.document_label}号、行号及批号已经登记，不可重复登记', code='duplicate_registration',
            ) from exc
        raise
