"""Transactional source ownership, retries and redacted master-data receipts."""
import json
from hmac import compare_digest, digest
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, transaction
from django.views.decorators.debug import sensitive_variables

from apps.business_codes.models import BusinessCode
from apps.core.models import Dept
from apps.masterdata.models import Material, MaterialCategory

from .inbound_errors import InboundError
from .models import InboundLog, MasterDataInboundConfig, MasterDataInboundOwnership


FIELD_COLUMNS = {'category': 'category_id', 'dept_code': 'dept_id'}

# 历史上出现过的受管字段集合（由旧到新）。契约收窄后仍按这些集合识别旧归属摘要，
# 命中即按当前字段集合重算一次，避免把「字段契约变化」误判成「本地被人改过」。
PREVIOUS_MANAGED_FIELD_SETS = (
    # 最早：整份 MES 快照都算受管字段。
    ('code', 'name', 'material_type', 'unit', 'spec', 'drawing_no', 'remark', 'mes_source_id', 'mes_category',
     'mes_model', 'mes_source_type', 'brand', 'unit_convert', 'net_weight', 'gross_weight', 'mes_color',
     'mes_size', 'mes_definition'),
    # 删除 MES 快照列之后、补入分类与状态之前。
    ('code', 'name', 'material_type', 'unit', 'spec', 'drawing_no', 'remark',
     'mes_source_id', 'mes_category', 'mes_model', 'mes_source_type'),
    # 补入分类与状态之后、删除 MES 来源字段之前。
    ('code', 'name', 'material_type', 'category', 'unit', 'spec', 'drawing_no', 'status', 'remark',
     'mes_source_id', 'mes_category', 'mes_model', 'mes_source_type'),
)


def unavailable():
    return InboundError(503, 'service_unavailable', '该主数据接收接口尚未启用或暂不可用。')


def collision():
    return InboundError(409, 'masterdata_conflict', '编码或来源标识已被占用，或本地记录已变更。')


def invalid_reference():
    return InboundError(400, 'invalid_reference', '找不到唯一启用的部门。', fields={'dept_code': ['请核对部门编码。']})


def locked_receiver(interface):
    config = MasterDataInboundConfig.objects.select_for_update().filter(pk=interface).first()
    if not config or not config.enabled:
        raise unavailable()
    return config


def canonical_json(value):
    return json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=True,
                      separators=(',', ':'), sort_keys=True, allow_nan=False)


def fingerprint(config, namespace, value):
    return digest(config.digest_key.bytes, canonical_json([namespace, value]).encode('ascii'), 'sha256').hex()


def inspection_type(interface):
    return f'MD_{interface.upper()}'


# 接口监控的「执行明细」需要展示本次传递的字段；这些字段对外可见，故只保留白名单键并截断。
RECEIPT_FIELD_LIMIT = 60
RECEIPT_VALUE_LENGTH = 500
RECEIPT_HIDDEN_KEYS = frozenset({'request_id', 'mes_source_id', 'password', 'token', 'secret'})


CATEGORY_KEY = 'category'


def receipt_fields(data):
    """把本次提交的受管字段整理成可展示的明细：脱敏、去空、限长；分类换成名称。"""
    data = dict(data or {})
    category = data.get(CATEGORY_KEY)
    category_name = None
    if category is not None:
        category_name = MaterialCategory.objects.filter(pk=category).values_list('name', flat=True).first()
    fields = {}
    for name, value in data.items():
        if name in RECEIPT_HIDDEN_KEYS or name == CATEGORY_KEY or len(fields) >= RECEIPT_FIELD_LIMIT:
            continue
        if isinstance(value, (list, tuple, dict)) or value is None or value == '':
            continue
        fields[name] = str(value)[:RECEIPT_VALUE_LENGTH]
    if category_name:
        fields[CATEGORY_KEY] = category_name[:RECEIPT_VALUE_LENGTH]
    return fields


def record_failure(interface, error, data=None):
    # 失败时不记录外部业务编码；只保留校验过的字段值，便于对接方核对差异。
    from .inbound_errors import failure_reason
    payload = {'source_system': 'standard_inbound', 'error_code': error.code,
               'error_detail': error.logged_reason or failure_reason(error)}
    fields = receipt_fields(data)
    if fields:
        payload['fields'] = fields
    InboundLog.objects.create(request_id=uuid4().hex, inspection_type=inspection_type(interface), source_no='',
                              result_code=error.status, raw_payload=payload)


def record_result(config, request_id, owner, action, request_digest, data=None):
    payload = {'source_system': 'standard_inbound', 'action': action,
               'record_id': owner.record_id, 'request_digest': request_digest}
    fields = receipt_fields(data)
    if fields:
        payload['fields'] = fields
    InboundLog.objects.create(request_id=request_id, inspection_type=inspection_type(config.pk),
                              source_no=owner.code_key, result_code=0, raw_payload=payload)


def managed_fingerprint(config, obj, fields):
    """外部字段名落到模型外键列名后计算摘要；只取可 JSON 化的列值。"""
    values = {name: getattr(obj, FIELD_COLUMNS.get(name, name)) for name in fields}
    return fingerprint(config, 'managed:v1', values)


def _apply_values(obj, data):
    changed = set()
    for name, value in data.items():
        if name == 'category':
            # 分类按主键接收，写入前换成模型实例；只接受已建立的分类。
            if value is None:
                obj.category_id = None
                changed.add('category_id')
                continue
            categories = list(MaterialCategory.objects.filter(pk=value).values_list('pk', flat=True)[:1])
            if not categories:
                raise InboundError(400, 'invalid_reference', '找不到指定的产品分类。',
                                   fields={'category': ['请核对分类 ID。']})
            if obj.category_id != value:
                obj.category_id = value
                changed.add('category_id')
            continue
        if name == 'dept_code':
            name = 'dept_id'
            if value is not None:
                departments = list(Dept.objects.select_for_update().filter(
                    code=value, is_active=True,
                ).values_list('pk', flat=True)[:2])
                if len(departments) != 1:
                    raise invalid_reference()
                value = departments[0]
        if getattr(obj, name) != value:
            setattr(obj, name, value)
            changed.add('dept' if name == 'dept_id' else name)
    return changed


@sensitive_variables('obj')
def _save(obj, changed=None):
    if isinstance(obj, Material):
        # Preserve normal material history without treating the external principal as a Django user.
        obj._history_user = None
        obj._change_reason = '标准主数据入站'
    try:
        obj.full_clean(validate_unique=False, validate_constraints=False)
    except ValidationError:
        # DB/model ValidationError can echo the submitted value. Return fixed detail.
        raise InboundError(400, 'invalid_payload', '请求字段未通过主数据校验。') from None
    try:
        with transaction.atomic():
            if changed is None:
                obj.save(force_insert=True)
            else:
                obj.save(update_fields=sorted(changed | {'updated_at'}))
    except IntegrityError as exc:
        # Only uniqueness violations are conflicts. Treat other DB integrity errors as storage failures.
        if getattr(exc.__cause__, 'sqlstate', None) == '23505' or getattr(exc.__cause__, 'pgcode', None) == '23505':
            raise collision() from None
        raise
    # Normalize values to the persisted representation (e.g. Decimal scale).
    obj.refresh_from_db()


@sensitive_variables()
def accept(config, serializer, data):
    """Must be called holding the interface config row lock in this transaction."""
    # 摘要只接受可 JSON 化的原始值；外键在这里折算成主键，避免把模型实例写进摘要。
    data = {name: getattr(value, 'pk', value) if not isinstance(value, bool) else value
            for name, value in data.items()}
    delivery_id = data.pop('request_id', None)
    fields = tuple(name for name in serializer.fields if name != 'request_id')
    model = serializer.Meta.model
    code = data['code']
    code_key = fingerprint(config, 'code:v1', code.lower())
    request_digest = fingerprint(config, 'payload:v1', data)
    request_id = fingerprint(config, 'delivery:v1', delivery_id) if delivery_id else request_digest
    previous = InboundLog.objects.filter(request_id=request_id, inspection_type=inspection_type(config.pk),
                                         result_code=0).values_list('raw_payload', flat=True).first()
    owner = MasterDataInboundOwnership.objects.filter(interface=config, code_key=code_key).first()
    if owner is None:
        if previous or BusinessCode.objects.filter(pk=code.lower()).exists() or model.objects.filter(code__iexact=code).exists():
            raise collision()
        obj = model()
        _apply_values(obj, data)
        _save(obj)
        owner = MasterDataInboundOwnership.objects.create(interface=config, code_key=code_key, record_id=obj.pk,
                                                           fingerprint=managed_fingerprint(config, obj, fields))
        action = 'created'
    else:
        obj = model.objects.select_for_update().filter(pk=owner.record_id).first()
        if obj is None or obj.code != code:
            raise collision()
        if not compare_digest(owner.fingerprint, managed_fingerprint(config, obj, fields)):
            # 历史归属摘要按旧字段集合记录：本地受管字段未动时按当前字段集合重算并放行一次。
            legacy_matches = any(
                compare_digest(owner.fingerprint, managed_fingerprint(config, obj, legacy))
                for legacy in PREVIOUS_MANAGED_FIELD_SETS
                if set(legacy) <= {field.name for field in model._meta.concrete_fields}
            )
            if not legacy_matches:
                raise collision()
            owner.fingerprint = managed_fingerprint(config, obj, fields)
            owner.save(update_fields=['fingerprint', 'updated_at'])
        if previous:
            if previous.get('record_id') != obj.pk or previous.get('request_digest') != request_digest:
                raise collision()
            return obj, 'unchanged'
        changed = _apply_values(obj, data)
        action = 'unchanged'
        if changed:
            _save(obj, changed)
            owner.fingerprint = managed_fingerprint(config, obj, fields)
            owner.save(update_fields=['fingerprint', 'updated_at'])
            action = 'updated'
    record_result(config, request_id, owner, action, request_digest, data)
    return obj, action
