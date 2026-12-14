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
    request_id = StrictString(max_length=128, required=False, label='投递标识',
                              help_text='选填；同一投递重试使用相同标识，新投递使用新标识。未提供时按报文内容去重。')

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
        fields['code'].help_text = '稳定的外部业务编码；JSON 字符串，区分大小写，不允许变更。'
        return fields

    class Meta:
        validators = []


class ProductInput(MasterDataInput):
    class Meta(MasterDataInput.Meta):
        model = Material
        # 与「产品信息定义」表单逐项一致：编码、名称、物料类型、分类、规格、图号、基础单位、状态、备注。
        # 早期 MES 快照字段（mes_source_id 等）不再属于入站契约，避免外部系统覆盖本地来源映射。
        # 顺序与表单一致：编码、名称、物料类型、分类、规格、图号、基础单位、状态、备注。
        fields = ('code', 'name', 'request_id', 'material_type', 'category', 'spec', 'drawing_no', 'unit',
                  'status', 'remark')
        field_labels = {'code': '产品编码', 'name': '产品名称', 'material_type': '物料类型', 'category': '产品分类',
                        'unit': '基础单位', 'spec': '规格', 'drawing_no': '图号', 'status': '状态', 'remark': '备注'}
        extra_kwargs = {
            'material_type': {'required': True}, 'unit': {'required': True}, 'remark': {'max_length': 1024},
            'category': {'allow_null': True, 'required': False,
                         'help_text': 'QMS 物料分类 ID；不传或 null 表示未分类。'},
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
