"""出站字段和 URL 白名单；校验只检查字符串，不解析 DNS、不联网。"""
import re
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator, URLValidator


IQC_SOURCE_FIELDS = {
    'inspection_no': '来料检验单号',
    'result': '总判定（OK/NG）',
    'completed_at': '结单时间',
    'po_number': '采购单号',
    'material_code': '物料编码',
    'supplier_code': '供应商编码',
    'lot_no': '到货批次',
    'received_qty': '实收数量',
    'source_system': '到货来源系统',
}

validate_target_system = RegexValidator(r'\A[A-Za-z][A-Za-z0-9_-]{0,31}\Z', '目标系统编码仅支持英文字母开头及字母、数字、下划线或中划线。')
_validate_http_url = URLValidator(schemes=['http', 'https'])


def validate_target_url(value):
    error = ValidationError('目标地址必须是无账号、口令、查询参数或片段的 HTTP(S) URL。')
    # 拒绝编码或浏览器可能有歧义的分隔符；地址仅作为配置文本保存。
    if not isinstance(value, str) or any(c in value for c in '@?#\\%') or any(ord(c) <= 32 or ord(c) == 127 for c in value):
        raise error
    try:
        _validate_http_url(value)
        parts = urlsplit(value)
        port = parts.port
    except (ValidationError, ValueError):
        raise error from None
    if not parts.hostname or parts.username is not None or parts.password is not None or port == 0:
        raise error
    if not re.fullmatch(r'[A-Za-z0-9/._~:-]*', parts.path):
        raise ValidationError('目标地址路径仅支持常规 URL 路径字符，不得携带凭证。')


def validate_field_mapping(value):
    if not isinstance(value, dict) or not 1 <= len(value) <= 32:
        raise ValidationError('字段映射必须是包含 1 至 32 个字段的对象。')
    for target, source in value.items():
        if not isinstance(target, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,63}', target) or target in {
            '__proto__', 'prototype', 'constructor',
        }:
            raise ValidationError('目标字段名只能由字母、数字和下划线组成，不得以数字开头或使用保留字段名。')
        if not isinstance(source, str) or source not in IQC_SOURCE_FIELDS:
            raise ValidationError('来源字段不在来料检验完成事件的允许范围内。')
