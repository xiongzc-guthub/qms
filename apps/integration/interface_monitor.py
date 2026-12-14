"""接口监控：按「接口」聚合的只读视图。

监控数据全部来自已有配置与留痕，不新增业务表：
- 一个接口一行，谁能被监控由「启用的接口配置」决定，默认全部关闭。
- 执行明细只回放安全内容：业务字段、固定错误说明和哈希后的业务引用，
  绝不透出报文原文、账号、口令、令牌或请求头。
"""
import json
from collections.abc import Mapping

from django.db import models

from .inbound_credentials import current_config
from .inbound_service import INSPECTION_TYPE, current_purchase_arrival_config
from .masterdata_service import inspection_type as masterdata_inspection_type
from .models import (
    InboundLog,
    MasterDataInboundConfig,
    MasterDataInterface,
    OutboundConfig,
    OutboundReceipt,
    OutboundStatus,
)

# 执行明细里每个字段值、每段错误说明的最大长度，以及最多回放的字段个数。
FIELD_VALUE_LIMIT = 500
FIELD_COUNT_LIMIT = 60
ERROR_LIMIT = 200

# 错误对象中的结构化原因字段，其余键（error_code、request_digest、fingerprint 等内部标识）不对外。
ERROR_REASON_KEYS = ('error_detail', 'detail', 'error')

# 入站成功留痕中的技术摘要字段，不是业务传递字段，不进入执行明细。
# 失败留痕只有错误码和说明，因此错误相关键也不作为业务字段回放。
INBOUND_FIELDS_KEY = 'fields'
INBOUND_TECHNICAL_KEYS = frozenset({
    'source_system', 'action', 'record_id', 'request_digest', 'fingerprint', 'arrival_id',
    *ERROR_REASON_KEYS, 'error_code',
})
# 出站模拟回执中的技术字段，回执摘要已单独给出成功、失败判定。
OUTBOUND_TECHNICAL_KEYS = frozenset({'simulated', 'accepted', 'code'})
# 任何来源都不外泄的敏感键名；按子串匹配，`password`、`new_password`、`accessToken` 都命中。
SECRET_KEY_PARTS = ('password', 'passwd', 'secret', 'token', 'authorization', 'credential',
                    'private_key', 'api_key', 'apikey', 'signature', 'bank_account')

GROUP_AUTH = '公共鉴权'
GROUP_MASTER_DATA = '基础数据'
GROUP_INSPECTION = '检验管理'
GROUP_OUTBOUND = '出站配置'
GROUP_ORDER = (GROUP_AUTH, GROUP_MASTER_DATA, GROUP_INSPECTION, GROUP_OUTBOUND)

DIRECTION_INBOUND = 'INBOUND'
DIRECTION_OUTBOUND = 'OUTBOUND'
STATUS_SUCCESS = 'SUCCESS'
STATUS_FAILED = 'FAILED'

MASTER_DATA_LABELS = {
    MasterDataInterface.PRODUCT.value: '产品信息',
    MasterDataInterface.SUPPLIER.value: '供应商信息',
    MasterDataInterface.PERSONNEL.value: '人员信息',
    MasterDataInterface.PROCESS.value: '工序信息',
}

UNIFIED_AUTH_KEY = 'unified-auth'
PURCHASE_ARRIVAL_KEY = 'purchase-arrivals'


def outbound_key(config):
    return f'outbound-{config.pk}-{config.target_system.casefold()}'


def clamp_text(value, limit=FIELD_VALUE_LIMIT):
    """把任意值收敛成可 JSON 化的短文本；超长截断并标注，绝不返回原始对象。"""
    if value is None:
        return ''
    if isinstance(value, bool):
        return '是' if value else '否'
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, Mapping):
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    elif isinstance(value, (list, tuple, set)):
        text = '、'.join(clamp_text(item, limit) for item in list(value)[:FIELD_COUNT_LIMIT])
    else:
        text = str(value)
    if len(text) > limit:
        return f'{text[:limit - 1]}…'
    return text


def safe_error(value, limit=ERROR_LIMIT):
    """固定错误说明；没有可回放的说明时返回空串，不伪造原因。"""
    return clamp_text(value, limit) if value else ''


def is_secret_key(key):
    lowered = str(key).casefold()
    return any(part in lowered for part in SECRET_KEY_PARTS)


def safe_fields(raw, technical_keys=frozenset()):
    """只保留业务字段：去敏感键、去技术字段、按 60 键 500 字上限收敛。"""
    if not isinstance(raw, Mapping):
        return {}
    fields = {}
    for key, value in raw.items():
        if len(fields) >= FIELD_COUNT_LIMIT:
            break
        if technical_keys and key in technical_keys:
            continue
        if is_secret_key(key):
            continue
        fields[str(key)] = clamp_text(value, FIELD_VALUE_LIMIT)
    return fields


def masked_reference(raw, provided=''):
    """业务引用只回放哈希摘要或明确的业务单号，不还原外部标识明文。"""
    if not isinstance(raw, Mapping):
        return ''
    if raw.get('arrival_id'):
        return f'到货记录 #{raw["arrival_id"]}'
    if raw.get('record_id'):
        return f'业务记录 #{raw["record_id"]}'
    if provided:
        return clamp_text(provided)
    return ''


def inbound_status(result_code):
    return STATUS_SUCCESS if result_code == 0 else STATUS_FAILED


def inbound_error(raw):
    """入站留痕只保存固定错误说明；结构不符或缺失时返回空串。"""
    if not isinstance(raw, Mapping):
        return ''
    for key in ERROR_REASON_KEYS:
        if value := raw.get(key):
            return safe_error(value)
    return ''


def inbound_fields(raw):
    """回执把本次传递的字段放在 fields 下，展开成明细；技术键不进明细。"""
    if not isinstance(raw, Mapping):
        return {}
    submitted = raw.get(INBOUND_FIELDS_KEY)
    if isinstance(submitted, Mapping):
        return safe_fields(submitted, INBOUND_TECHNICAL_KEYS)
    return safe_fields(raw, INBOUND_TECHNICAL_KEYS)


def outbound_status(status):
    return STATUS_SUCCESS if status == OutboundStatus.SUCCESS else STATUS_FAILED


def outbound_fields(payload, receipt):
    """映射后的业务报文 + 回执摘要；回执里的技术标识不重复回放。"""
    fields = safe_fields(payload)
    summary = safe_fields(receipt, OUTBOUND_TECHNICAL_KEYS)
    for key, value in summary.items():
        if len(fields) >= FIELD_COUNT_LIMIT:
            break
        fields[f'回执.{key}' if key in fields else key] = value
    return fields


class InterfaceRow:
    """一个可监控接口的静态描述和它的留痕过滤条件。"""

    __slots__ = ('key', 'group', 'name', 'direction', 'method', 'path', 'enabled', 'log_filters')

    def __init__(self, *, key, group, name, direction, method, path, enabled, log_filters):
        self.key = key
        self.group = group
        self.name = name
        self.direction = direction
        self.method = method
        self.path = path
        self.enabled = enabled
        self.log_filters = log_filters


def _masterdata_switches():
    # 缺失的配置行等同于关闭，和入站接口的实际判断保持一致。
    return dict(MasterDataInboundConfig.objects.values_list('interface', 'enabled'))


def interface_definitions():
    """按启用开关拼出接口清单，顺序即界面行顺序：公共鉴权 → 基础数据 → 检验管理 → 出站配置。"""
    auth = current_config()
    arrival = current_purchase_arrival_config()
    switches = _masterdata_switches()
    definitions = [InterfaceRow(
        key=UNIFIED_AUTH_KEY, group=GROUP_AUTH, name='统一鉴权', direction=DIRECTION_INBOUND, method='POST',
        path='/api/v1/integration/inbound/token/', enabled=bool(auth and auth.enabled),
        log_filters={'inspection_type': 'TOKEN_EXCHANGE'},
    )]
    # 基础数据固定按模型枚举顺序（产品、供应商、人员、工序），与接口配置页签一致。
    for key in MasterDataInterface:
        definitions.append(InterfaceRow(
            key=f'masterdata-{key.value}', group=GROUP_MASTER_DATA, name=MASTER_DATA_LABELS[key.value],
            direction=DIRECTION_INBOUND, method='POST', path=f'/api/v1/integration/inbound/master-data/{key.value}/',
            enabled=bool(switches.get(key.value, False)),
            log_filters={'inspection_type': masterdata_inspection_type(key)},
        ))
    definitions.append(InterfaceRow(
        key=PURCHASE_ARRIVAL_KEY, group=GROUP_INSPECTION, name='采购到货接收', direction=DIRECTION_INBOUND,
        method='POST', path='/api/v1/integration/mes/purchase-arrivals/',
        enabled=bool(arrival and arrival.enabled), log_filters={'inspection_type': INSPECTION_TYPE},
    ))
    for config in OutboundConfig.objects.all().order_by('id'):
        definitions.append(InterfaceRow(
            key=outbound_key(config), group=GROUP_OUTBOUND, name=f'{config.target_system} 出站',
            direction=DIRECTION_OUTBOUND, method='POST', path=config.target_url,
            enabled=config.is_active, log_filters={'config_id': config.pk},
        ))
    return definitions


def ordered_rows(rows):
    """按分组稳定排序，组内保持 interface_definitions 的定义顺序。"""
    return sorted(rows, key=lambda row: group_rank(row['group']))


def _inbound_statistics(filters):
    """一次分组统计取到成功、失败数与最后时刻，避免每行再查两次。"""
    rows = InboundLog.objects.filter(**filters).values('result_code').annotate(
        total=models.Count('id'),
        last_at=models.Max('created_at'),
    )
    return {
        inbound_status(row['result_code']): (row['total'], row['last_at'])
        for row in rows
    }


def _outbound_statistics(filters):
    rows = OutboundReceipt.objects.filter(**filters).values('status').annotate(
        total=models.Count('id'),
        last_at=models.Max('created_at'),
    )
    return {outbound_status(row['status']): (row['total'], row['last_at']) for row in rows}


def _last_failure(filters, source):
    """最后一条失败的安全原因；入站取留痕中的固定说明，出站取回执里的错误快照。"""
    if source == 'INBOUND':
        raw = InboundLog.objects.filter(result_code__gt=0, **filters).order_by(
            '-created_at', '-id').values_list('raw_payload', flat=True).first()
        return inbound_error(raw)
    return safe_error(OutboundReceipt.objects.filter(
        status=OutboundStatus.FAILURE, **filters,
    ).order_by('-created_at', '-id').values_list('error', flat=True).first())


def summarize(definition):
    """把配置与留痕合并成监控表的一行。"""
    source = 'INBOUND' if definition.direction == DIRECTION_INBOUND else 'OUTBOUND'
    if source == 'INBOUND':
        stats = _inbound_statistics(definition.log_filters)
    else:
        stats = _outbound_statistics(definition.log_filters)
    success_count, success_at = stats.get(STATUS_SUCCESS, (0, None))
    failure_count, failure_at = stats.get(STATUS_FAILED, (0, None))
    candidates = [(success_at, STATUS_SUCCESS), (failure_at, STATUS_FAILED)]
    candidates = [(moment, status) for moment, status in candidates if moment is not None]
    last_at, last_status = max(candidates, default=(None, ''), key=lambda item: item[0])
    return {
        'key': definition.key,
        'group': definition.group,
        'name': definition.name,
        'direction': definition.direction,
        'method': definition.method,
        'path': definition.path,
        'enabled': definition.enabled,
        'success_count': success_count,
        'failure_count': failure_count,
        'last_status': last_status,
        'last_at': last_at,
        'last_error': _last_failure(definition.log_filters, source) if last_status == STATUS_FAILED else '',
    }


def group_rank(group):
    try:
        return GROUP_ORDER.index(group)
    except ValueError:
        return len(GROUP_ORDER)


def matches_search(row, needle):
    if not needle:
        return True
    haystack = ' '.join(str(row[name] or '') for name in ('key', 'name', 'direction', 'path', 'group'))
    return needle.casefold() in haystack.casefold()


def is_valid_key(key):
    return isinstance(key, str) and 0 < len(key) <= 100


def find_definition(key):
    return next((row for row in interface_definitions() if row.key == key), None)


def execution_statuses():
    return (STATUS_SUCCESS, STATUS_FAILED)


def execution_queryset(definition, status):
    """执行明细只读取留痕表本身，按时间倒序；字段先取回字节，再逐行脱敏。"""
    if definition.direction == DIRECTION_INBOUND:
        rows = InboundLog.objects.filter(**definition.log_filters)
        if status:
            rows = rows.filter(result_code=0) if status == STATUS_SUCCESS else rows.filter(result_code__gt=0)
        return rows.order_by('-created_at', '-id')
    rows = OutboundReceipt.objects.filter(**definition.log_filters)
    if status:
        rows = rows.filter(status=OutboundStatus.SUCCESS if status == STATUS_SUCCESS else OutboundStatus.FAILURE)
    return rows.order_by('-created_at', '-id').select_related('event')


def execution_row(definition, row):
    """入站：固定错误说明 + 安全业务字段；出站：映射报文 + 回执摘要。"""
    if definition.direction == DIRECTION_INBOUND:
        raw = row.raw_payload
        return {
            'id': row.pk,
            'status': inbound_status(row.result_code),
            'error': inbound_error(raw),
            'source_ref': masked_reference(raw, row.source_no),
            'occurred_at': row.created_at,
            'fields': inbound_fields(raw),
            # 早期留痕只存摘要，没有字段快照；界面据此说明「历史记录不含字段」而非「功能异常」。
            'fields_recorded': isinstance(raw, Mapping) and INBOUND_FIELDS_KEY in raw,
        }
    return {
        'id': row.pk,
        'status': outbound_status(row.status),
        'error': safe_error(row.error),
        'source_ref': clamp_text(row.event.source_no) if row.event_id else '',
        'occurred_at': row.created_at,
        'fields': outbound_fields(row.payload, row.receipt),
        # 出站回执一直保存映射报文，取不到字段只可能是报文为空。
        'fields_recorded': True,
    }