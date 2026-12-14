"""Manifest and OpenAPI examples both reference the actual request serializers."""
from django.urls import reverse
from drf_spectacular.utils import OpenApiExample
from rest_framework import serializers

from .inbound_credentials import invalid_credential
from .inbound_errors import InboundError
from .masterdata_serializers import INPUTS, StrictBoolean
from .masterdata_service import collision, invalid_reference, unavailable
from .models import MasterDataInterface

REQUEST_EXAMPLES = {
    'product': {'code': 'MD-MAT-001', 'name': '样例光学片', 'request_id': 'product-001-r1',
                'material_type': 'RAW', 'unit': '片', 'spec': '100 mm', 'drawing_no': 'A-001',
                'status': 'ENABLED', 'remark': '联调样例'},
    'supplier': {'code': 'MD-SUP-001', 'name': '样例供应商', 'request_id': 'supplier-001-r1',
                 'tax_rate': '13.00', 'settlement_method': '月结', 'quotation_enabled': True},
    'personnel': {'code': 'MD-PER-001', 'name': '样例员工', 'request_id': 'personnel-001-r1', 'position': '质检员'},
    'process': {'code': 'MD-PROC-001', 'name': '样例清洗', 'request_id': 'process-001-r1', 'is_active': True},
}


def success_body(record_id, code, action):
    return {'code': 0, 'data': {'id': record_id, 'code': code, 'action': action}}


def error_body(error):
    body = {'code': error.code, 'detail': error.detail}
    if error.fields:
        body['fields'] = error.fields
    return body


def invalid_payload(fields=None):
    return InboundError(400, 'invalid_payload', '请求字段未通过校验。', fields=fields)


def success_examples(interface):
    code = REQUEST_EXAMPLES[interface]['code']
    return [{'status': status, 'label': label, 'body': success_body(1, code, action)}
            for status, label, action in ((201, '新建', 'created'), (200, '更新', 'updated'), (200, '重试或无变更', 'unchanged'))]


def error_examples(interface):
    examples = [
        ('报文字段无效', invalid_payload({'code': ['必须是无控制字符的 JSON 字符串。']})),
        ('JSON 格式错误', InboundError(400, 'invalid_json', '请求体不是有效的 JSON。')),
        ('无有效标准入站凭证', invalid_credential()),
        ('请求方法不受支持', InboundError(405, 'method_not_allowed', '仅支持 POST 请求。')),
        ('请求媒体类型不支持', InboundError(415, 'unsupported_media_type', '仅支持 application/json 请求体。')),
        ('编码冲突或本地记录有改动', collision()),
        ('接口未启用或不可用', unavailable()),
    ]
    if interface == MasterDataInterface.PERSONNEL:
        examples.append(('部门编码不能唯一匹配', invalid_reference()))
    return [{'status': error.status, 'label': label, 'body': error_body(error)} for label, error in examples]


def openapi_examples(interface):
    return [OpenApiExample('请求示例', value=REQUEST_EXAMPLES[interface], request_only=True)] + [
        OpenApiExample(example['label'], value=example['body'], response_only=True, status_codes=[str(example['status'])])
        for example in success_examples(interface) + error_examples(interface)
    ]


def field_manifest(name, field):
    item = {'name': name, 'label': str(field.label or name), 'type': 'string', 'required': field.required,
            'nullable': field.allow_null, 'help': str(field.help_text or '')}
    if isinstance(field, serializers.Serializer):
        item.update(type='object', fields=[field_manifest(key, child) for key, child in field.fields.items()])
    elif isinstance(field, StrictBoolean):
        item['type'] = 'boolean'
    elif isinstance(field, serializers.DecimalField):
        item.update(type='decimal', max_digits=field.max_digits, decimal_places=field.decimal_places)
        for key in ('min_value', 'max_value'):
            if (value := getattr(field, key)) is not None:
                item[key] = str(value)
    elif isinstance(field, serializers.EmailField):
        item['format'] = 'email'
    if isinstance(field, serializers.ChoiceField):
        item['choices'] = [{'value': value, 'label': str(label)} for value, label in field.choices.items()]
    for key in ('max_length', 'min_length', 'allow_blank'):
        if (value := getattr(field, key, None)) is not None:
            item[key] = value
    return item


DESCRIPTIONS = {
    'product': ('创建或更新本接口创建的物料；字段与「产品信息定义」表单一致，QMS 检验属性不写入。'
                '含已停用字段的旧报文将返回 400（invalid_payload）；修改已接收报文后不得复用原投递标识。'),
    'supplier': '创建或更新本接口创建的供应商；字段与「供应商定义」表单一致，不接受门户身份或银行账号。',
    'personnel': '创建或更新本接口创建的业务人员档案，不创建系统用户或授予权限。',
    'process': '创建或更新本接口创建的本地工序，不修改工序报废规则或检验历史。',
}


def manifest():
    return {'version': 1, 'interfaces': [
        {'key': key.value, 'label': key.label, 'method': 'POST', 'path': reverse(f'inbound-masterdata-{key.value}'),
         'description': DESCRIPTIONS[key] + '省略的选填字段保持原值，本地或已被人工更改受管字段的记录不覆盖。',
         'fields': [field_manifest(name, field) for name, field in INPUTS[key]().fields.items()],
         'request_example': REQUEST_EXAMPLES[key], 'response_examples': success_examples(key),
         'error_examples': error_examples(key)}
        for key in MasterDataInterface
    ]}
