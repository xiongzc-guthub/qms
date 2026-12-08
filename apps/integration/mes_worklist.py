"""MES 过程检、末检待办白名单适配；此模块不联网、不落库。"""

from dataclasses import dataclass
from typing import Literal

InspectionType = Literal['PROCESS', 'LAST_PIECE']
_SOURCE_TYPES = {2: 'PROCESS', 9: 'LAST_PIECE'}


def _identifier(value):
    # 布尔值在 Python 中是 int 子类，但不是来源标识。
    if type(value) is int and value > 0:
        return str(value)
    raise ValueError('MES 待检标识必须是正整数')


def _text(value):
    if value is None:
        return ''
    if not isinstance(value, str) or '\x00' in value:
        raise ValueError('MES 待检文本字段格式无效')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as exc:
        raise ValueError('MES 待检文本不是有效字符') from exc
    return value.strip()


@dataclass(frozen=True, slots=True)
class MesWorklistItem:
    inspection_type: InspectionType
    source_row_id: str
    task_card_id: str
    work_order_id: str
    process_id: str
    task_card_no: str
    shop_task_no: str
    product_code: str
    product_name: str
    product_spec: str
    process_code: str
    process_name: str
    source_created_at: str

    @property
    def source_key(self):
        return self.inspection_type, self.source_row_id


def map_pending_worklist_item(row: dict, *, expected_type: InspectionType) -> MesWorklistItem:
    """仅接收已确认类型的 MES 待检行，不从任务卡或配置推导行标识。"""
    raw_type = row.get('qualityType')
    if type(raw_type) is not int or _SOURCE_TYPES.get(raw_type) != expected_type or expected_type not in _SOURCE_TYPES.values():
        raise ValueError('MES 待检行与请求的检验类型不一致')
    pending = row.get('isQuality')
    if type(pending) is not int or pending != 0:
        raise ValueError('不接收非待检或未知检验状态的 MES 记录')
    return MesWorklistItem(
        inspection_type=expected_type,
        source_row_id=_identifier(row.get('id')),
        task_card_id=_identifier(row.get('cardTaskId')),
        work_order_id=_identifier(row.get('woId')),
        process_id=_identifier(row.get('processId')),
        task_card_no=_text(row.get('cardNumber')),
        shop_task_no=_text(row.get('shopTaskNo')),
        product_code=_text(row.get('productCode')),
        product_name=_text(row.get('productName')),
        product_spec=_text(row.get('productSpec')),
        process_code=_text(row.get('processCode')),
        process_name=_text(row.get('processName')),
        source_created_at=_text(row.get('createdDate')),
    )
