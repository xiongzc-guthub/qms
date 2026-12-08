"""过程检与末件检的标准预览：类型和范围均明确指定，不派单、不判定。"""

from dataclasses import asdict, dataclass
from hashlib import sha256
import json

from django.db.models import Q

from apps.qc_config.models import InspectionCategory
from apps.qc_pqc.models import PqcInspectionContent

from .models import ProcessSamplingItem


@dataclass(frozen=True, slots=True)
class ProcessStandardScope:
    material_id: int | None
    process_step_id: int | None
    inspection_category_id: int


@dataclass(frozen=True, slots=True)
class ProcessStandardItem:
    id: int
    item_name: str
    value_type: str
    check_method_id: int
    check_method_name: str
    tool: str
    standard: str
    lower_limit: str | None
    upper_limit: str | None
    unit: str
    is_key: bool


def inspection_categories(*, inspection_type: ProcessSamplingItem.InspectionType):
    """仅允许本类型类别；若数据被绕过命令双重分配，则不对任何类型开放。"""
    types = ProcessSamplingItem.InspectionType
    if inspection_type not in types.values:
        raise ValueError('不支持的检验类型')
    assignments = {
        types.LAST_PIECE: 'last_piece_assignment', types.FINISHED_RECEIPT: 'finished_receipt_assignment',
        types.SHIPMENT: 'shipment_assignment', types.TRANSFER: 'transfer_assignment',
        types.SALES_RETURN: 'sales_return_assignment', types.PRODUCTION_RETURN: 'production_return_assignment',
    }
    # 新定义直接按归属参与执行；旧分配仅用于兼容未归属记录，同时拒绝冲突数据。
    other_assignments_absent = {f'{name}__isnull': True for kind, name in assignments.items() if kind != inspection_type}
    own_assignment = assignments.get(inspection_type)
    legacy = Q(work_type='', **({f'{own_assignment}__isnull': False} if own_assignment else {}))
    return InspectionCategory.objects.filter(Q(work_type=inspection_type) | legacy, is_active=True, **other_assignments_absent)


def get_process_standard_preview(scope: ProcessStandardScope, *,
                                 inspection_type: ProcessSamplingItem.InspectionType) -> dict:
    """严格匹配本地标准范围；通用和无工序都是独立范围。"""
    if scope.process_step_id is None and inspection_type == ProcessSamplingItem.InspectionType.PROCESS:
        raise ValueError('过程检必须选择工序')
    ids = [scope.inspection_category_id]
    ids.extend(value for value in (scope.material_id, scope.process_step_id) if value is not None)
    if any(type(value) is not int or not 1 <= value <= 2**63 - 1 for value in ids):
        raise ValueError('检验范围必须使用有效的 QMS 定义编号')
    # 在同一条查询中检查类别归属及读取标准，杜绝取到另一类型的项目。
    contents = PqcInspectionContent.objects.filter(
        material_id=scope.material_id,
        process_step_id=scope.process_step_id,
        inspection_category_id=scope.inspection_category_id,
        inspection_category_id__in=inspection_categories(inspection_type=inspection_type).values('pk'),
    ).select_related('material', 'process_step', 'inspection_category', 'check_method').order_by('sort_order', 'pk')
    items = []
    for entry in contents:
        if not entry.is_effective:
            continue
        items.append(asdict(ProcessStandardItem(
            id=entry.pk, item_name=entry.item_name, value_type=entry.value_type,
            check_method_id=entry.check_method_id, check_method_name=entry.check_method.name,
            tool=entry.tool, standard=entry.effective_standard, unit=entry.unit, is_key=entry.is_key,
            lower_limit=None if entry.lower_limit is None else format(entry.lower_limit, 'f'),
            upper_limit=None if entry.upper_limit is None else format(entry.upper_limit, 'f'),
        )))
    if not items:
        raise ValueError('所选范围和工序在本检验类型下没有已启用的检验内容，请核对类别归属')
    snapshot = {'scope': asdict(scope), 'items': items}
    # 保留既有过程检指纹协议；其他类型必须绑定类型，不能借用过程预览。
    fingerprint_input = snapshot if inspection_type == ProcessSamplingItem.InspectionType.PROCESS else {
        **snapshot, 'inspection_type': inspection_type,
    }
    payload = json.dumps(fingerprint_input, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return {**snapshot, 'fingerprint': sha256(payload.encode('utf-8')).hexdigest()}
