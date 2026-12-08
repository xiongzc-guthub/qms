"""公共配置接口：关联写入使用主键，读取同时提供中文名称。"""
from django.db import transaction
from rest_framework import serializers

from apps.business_codes.serializers import BusinessCodeSerializerMixin

from .category_ownership import CategoryReferences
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
    work_type = serializers.ChoiceField(choices=InspectionCategory.WorkType.choices, required=False)
    work_type_name = serializers.CharField(source="get_work_type_display", read_only=True)
    work_type_candidates = serializers.SerializerMethodField()
    work_type_locked = serializers.SerializerMethodField()

    class Meta(NamedEntrySerializer.Meta):
        model = InspectionCategory
        fields = NamedEntrySerializer.Meta.fields + (
            "work_type", "work_type_name", "work_type_candidates", "work_type_locked",
        )

    def _candidates(self, instance):
        if not hasattr(instance, "_ownership_candidates"):
            instance._ownership_candidates = CategoryReferences(instance).candidates
        return instance._ownership_candidates

    def get_work_type_candidates(self, instance):
        return self._candidates(instance)

    def get_work_type_locked(self, instance):
        return bool(self._candidates(instance))

    def validate(self, attrs):
        if self.instance is None and "work_type" not in attrs:
            raise serializers.ValidationError({"work_type": "请选择检验作业归属。"})
        return super().validate(attrs)

    @transaction.atomic
    def update(self, instance, validated_data):
        # 与关联配置写入使用同一类别行锁；不能根据表单载入时看到的旧引用状态改归属。
        locked = InspectionCategory.objects.select_for_update().get(pk=instance.pk)
        requested = validated_data.get("work_type", locked.work_type)
        if requested != locked.work_type:
            candidates = CategoryReferences(locked).candidates
            if len(candidates) > 1:
                raise serializers.ValidationError({"work_type": "该类别存在多个作业的历史引用，不能直接改分；请先核对引用。"})
            if candidates and (locked.work_type or requested != candidates[0]):
                raise serializers.ValidationError({"work_type": "该类别已被引用，只能保留实际作业归属。"})
        return super().update(locked, validated_data)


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
