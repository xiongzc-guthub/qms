"""Published allowlists; Django fields supply validation limits and metadata."""
from unicodedata import category

from django.db import models
from drf_spectacular.extensions import OpenApiSerializerExtension
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework.validators import UniqueValidator

from apps.core.models import Dept
from apps.masterdata.models import Material, Personnel, Supplier, material_code_validator
from apps.qc_config.models import ProcessStep

from .inbound_field_config import configured_fields
from .models import MasterDataInterface


class StrictObjectMixin:
    def to_internal_value(self, data):
        if isinstance(data, dict) and data.keys() - self.fields.keys():
            raise serializers.ValidationError({'non_field_errors': ['报文包含未定义字段。']})
        return super().to_internal_value(data)


class StrictObjectSchema(OpenApiSerializerExtension):
    target_class = StrictObjectMixin
    match_subclasses = True

    def map_serializer(self, auto_schema, direction):
        schema = auto_schema._map_serializer(self.target, direction, bypass_extensions=True)
        return {**schema, 'additionalProperties': False}


class StrictStringMixin:
    def to_internal_value(self, data):
        if not isinstance(data, str) or any(category(char) in {'Cc', 'Cs'} for char in data):
            raise serializers.ValidationError('必须是无控制字符的 JSON 字符串。')
        return super().to_internal_value(data)


class StrictString(StrictStringMixin, serializers.CharField):
    pass


class StrictEmail(StrictStringMixin, serializers.EmailField):
    pass


class StrictBoolean(serializers.BooleanField):
    def to_internal_value(self, data):
        if type(data) is not bool:
            raise serializers.ValidationError('必须是 JSON 布尔值。')
        return super().to_internal_value(data)


@extend_schema_field({'oneOf': [{'type': 'string', 'format': 'decimal'}, {'type': 'number'}]})
class StrictDecimal(serializers.DecimalField):
    def to_internal_value(self, data):
        if type(data) not in (int, float, str):
            raise serializers.ValidationError('必须是十进制字符串或 JSON 数字。')
        value = super().to_internal_value(data)
        return value.copy_abs() if value.is_zero() else value


class MasterDataInput(StrictObjectMixin, serializers.ModelSerializer):
    request_id = StrictString(
        max_length=128, required=False, label='投递标识',
        help_text='投递批次号，不是记录主键。仅用于同一次推送的重试去重：同一标识配相同内容不会重复处理，'
                  '配不同内容会被拒绝（409）。改了内容请换新标识或干脆不传；不传时按报文内容去重。',
    )

    serializer_field_mapping = {
        **serializers.ModelSerializer.serializer_field_mapping,
        models.CharField: StrictString,
        models.TextField: StrictString,
        models.EmailField: StrictEmail,
        models.BooleanField: StrictBoolean,
        models.DecimalField: StrictDecimal,
    }

    def get_fields(self):
        fields = super().get_fields()
        # 文档里的中文名要与界面表单一致；模型 verbose_name 作缺省。
        labels = getattr(self.Meta, 'field_labels', {})
        for name, field in fields.items():
            if name in {'dept_code', 'request_id'}:
                continue  # External reference uses Dept.code, never a QMS row ID.
            model_field = self.Meta.model._meta.get_field(name)
            field.label = labels.get(name) or str(model_field.verbose_name)
            if not field.help_text:
                field.help_text = model_field.help_text or model_field.db_comment or ''
            # Identity conflicts are resolved under the receiver transaction, not here.
            field.validators = [v for v in field.validators if not isinstance(v, UniqueValidator)]
        fields['code'].help_text = (
            '记录唯一键：同一编码再次提交按修改处理（200 updated），内容未变返回 unchanged；'
            '编码已被占用返回 409。建好之后不允许改编码。'
        )
        return fields

    class Meta:
        validators = []


class ProductInput(MasterDataInput):
    class Meta(MasterDataInput.Meta):
        model = Material
        # 只接收界面可手工维护且外部确实提供的字段：编码、名称、规格、图号、基础单位、状态、备注。
        # 物料类型与分类由 QMS 本地维护（新建默认原材料、分类不再录入），不接受外部写入。
        fields = ('code', 'name', 'request_id', 'spec', 'drawing_no', 'unit', 'status', 'remark')
        field_labels = {'code': '产品编码', 'name': '产品名称', 'unit': '基础单位', 'spec': '规格',
                        'drawing_no': '图号', 'status': '状态', 'remark': '备注'}
        extra_kwargs = {
            'unit': {'required': True}, 'remark': {'max_length': 1024},
            'status': {'required': False, 'help_text': '不传时保留当前状态，新建默认启用。'},
        }


class SupplierInput(MasterDataInput):
    class Meta(MasterDataInput.Meta):
        model = Supplier
        # 与「供应商定义」表单逐项同序；报价标志为布尔，税率是百分数数值。
        # 早期 MES 来源标识不再属于入站契约。
        fields = ('code', 'name', 'request_id', 'address', 'tax_rate', 'supplier_type', 'contact_name', 'phone',
                  'email', 'payment_terms', 'settlement_method', 'bank_name', 'order_acceptance_method', 'remark',
                  'quotation_enabled', 'is_active')
        field_labels = {'code': '供应商编号', 'name': '供应商名称'}
        extra_kwargs = {'remark': {'max_length': 1024}}


class PersonnelInput(MasterDataInput):
    dept_code = StrictString(required=False, allow_null=True, max_length=Dept._meta.get_field('code').max_length,
                             label='所属部门编码', help_text='关联唯一已启用部门；null 表示移除部门关联。')

    class Meta(MasterDataInput.Meta):
        model = Personnel
        # 与人员表单同序：工号、姓名、所属部门、岗位、联系电话、电子邮箱、备注、是否启用。
        fields = ('code', 'name', 'request_id', 'dept_code', 'position', 'phone', 'email', 'remark', 'is_active')
        # 与人员档案界面一致：工号即人员编号，姓名即人员姓名。
        field_labels = {'code': '人员工号', 'name': '人员姓名'}
        extra_kwargs = {'remark': {'max_length': 1024}}


class ProcessInput(MasterDataInput):
    class Meta(MasterDataInput.Meta):
        model = ProcessStep
        fields = ('code', 'name', 'request_id', 'is_active', 'remark')
        field_labels = {'code': '工序编码', 'name': '工序名称'}
        extra_kwargs = {'code': {'validators': [material_code_validator]}}


class _ConfiguredInputMixin:
    """按参数字典调整契约：关闭的字段移出契约，改名的字段换成对外参数名。"""

    field_config: dict = {}

    def get_fields(self):
        fields = super().get_fields()
        if not self.field_config:
            return fields
        result = {}
        for name, field in fields.items():
            setting = self.field_config.get(name)
            if setting is None:
                result[name] = field
                continue
            if not setting['enabled']:
                continue  # 关闭：不在契约里，报文带上会被按未定义字段拒绝。
            external = setting['external'] or name
            if external != name:
                # 对外名不同：写入目标仍是内部字段名；source 与 source_attrs 要一起改，
                # DRF 的取值路径是构造时算好的 source_attrs。
                field.source = name
                field.source_attrs = name.split('.')
            result[external] = field
        return result


def configured_input(interface, field_config=None):
    """返回按当前参数字典配置好的请求序列化器类。

    受管字段集合固定取接口基础契约（去掉 request_id），不随参数启停或改名变化，
    否则改一次字典就会把所有历史归属摘要判成冲突。
    """
    base = INPUTS[interface]
    settings = configured_fields(interface.value) if field_config is None else field_config
    managed = tuple(name for name in base().fields if name != 'request_id')
    return type(f'{base.__name__}Configured', (_ConfiguredInputMixin, base),
                {'field_config': settings, 'managed_fields': managed})


INPUTS = {
    MasterDataInterface.PRODUCT: ProductInput,
    MasterDataInterface.SUPPLIER: SupplierInput,
    MasterDataInterface.PERSONNEL: PersonnelInput,
    MasterDataInterface.PROCESS: ProcessInput,
}


class ResultData(serializers.Serializer):
    id = serializers.IntegerField()
    code = serializers.CharField()
    action = serializers.ChoiceField(choices=[('created', '新建'), ('updated', '更新'), ('unchanged', '未变更')])


class MasterDataOutput(serializers.Serializer):
    code = serializers.IntegerField()
    data = ResultData()


class MasterDataErrorOutput(serializers.Serializer):
    code = serializers.CharField()
    detail = serializers.CharField()
    fields = serializers.DictField(required=False)
