"""公共配置接口：关联写入使用主键，读取同时提供中文名称。"""
from rest_framework import serializers

from apps.business_codes.serializers import BusinessCodeSerializerMixin

from .models import CheckMethod, InspectionCategory, ProcessScrapRule, ProcessStep, ScrapAttribute, ScrapType


def require_active_reference(instance, field, value, label):
    """拒绝新绑定停用项；原有引用可保留，允许编辑其他内容。"""
    if not value.is_active and (instance is None or getattr(instance, f"{field}_id") != value.pk):
        raise serializers.ValidationError(f"该{label}已停用，请选择启用项。")
    return value


class NamedEntrySerializer(BusinessCodeSerializerMixin, serializers.ModelSerializer):
    class Meta:
        fields = ("id", "code", "name", "remark", "is_active", "created_at", "updated_at")


class InspectionCategorySerializer(NamedEntrySerializer):
    class Meta(NamedEntrySerializer.Meta):
        model = InspectionCategory


class CheckMethodSerializer(NamedEntrySerializer):
    class Meta(NamedEntrySerializer.Meta):
        model = CheckMethod


class ScrapAttributeSerializer(NamedEntrySerializer):
    class Meta(NamedEntrySerializer.Meta):
        model = ScrapAttribute


class ProcessStepSerializer(NamedEntrySerializer):
    class Meta(NamedEntrySerializer.Meta):
        model = ProcessStep
        extra_kwargs = {"code": {"required": False, "allow_blank": True}}


class ScrapTypeSerializer(NamedEntrySerializer):
    scrap_attribute_name = serializers.CharField(source="scrap_attribute.name", read_only=True)

    class Meta(NamedEntrySerializer.Meta):
        model = ScrapType
        fields = NamedEntrySerializer.Meta.fields + (
            "scrap_attribute", "scrap_attribute_name",
        )

    def validate_scrap_attribute(self, value):
        return require_active_reference(self.instance, "scrap_attribute", value, "报废属性")


class ProcessScrapRuleSerializer(BusinessCodeSerializerMixin, serializers.ModelSerializer):
    process_name = serializers.CharField(source="process.name", read_only=True)
    scrap_type_name = serializers.CharField(source="scrap_type.name", read_only=True)
    scrap_attribute = serializers.IntegerField(source="scrap_type.scrap_attribute_id", read_only=True)
    scrap_attribute_name = serializers.CharField(source="scrap_type.scrap_attribute.name", read_only=True)

    class Meta:
        model = ProcessScrapRule
        fields = (
            "id", "code", "process", "process_name", "scrap_type", "scrap_type_name",
            "scrap_attribute", "scrap_attribute_name", "remark", "is_active", "created_at", "updated_at",
        )

    def validate_process(self, value):
        return require_active_reference(self.instance, "process", value, "工序")

    def validate_scrap_type(self, value):
        return require_active_reference(self.instance, "scrap_type", value, "报废类型")
