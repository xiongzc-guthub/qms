from rest_framework import serializers

from .constants import METHOD_CHOICES, TRIGGER_LABELS
from .models import PlanCategory, QcItem, QcPlan, QcPlanMethod


class PlanCategorySerializer(serializers.ModelSerializer):
    plan_count = serializers.IntegerField(source="plans.count", read_only=True)

    class Meta:
        model = PlanCategory
        fields = ["id", "name", "code", "sort", "is_active", "plan_count"]


class QcPlanMethodSerializer(serializers.ModelSerializer):
    method_label = serializers.CharField(source="get_method_display", read_only=True)
    standard_label = serializers.CharField(source="get_standard_display", read_only=True)

    class Meta:
        model = QcPlanMethod
        fields = [
            "id", "method", "method_label", "standard", "standard_label",
            "need_inspector", "extra", "remark", "sort",
        ]


class QcItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = QcItem
        fields = ["id", "name", "standard", "tool", "methods", "remark", "sort"]

    def validate_methods(self, value):
        allowed = {code for code, _ in METHOD_CHOICES}
        bad = set(value or []) - allowed
        if bad:
            raise serializers.ValidationError("存在非法检验方式：%s" % ", ".join(sorted(bad)))
        return value


class QcPlanListSerializer(serializers.ModelSerializer):
    """列表用：字段少、带分类名与统计。"""

    category_name = serializers.CharField(source="category.name", default="", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    item_count = serializers.IntegerField(read_only=True)
    method_names = serializers.SerializerMethodField()
    created_by_name = serializers.CharField(source="created_by.name", default="", read_only=True)
    guide_file_url = serializers.SerializerMethodField()

    class Meta:
        model = QcPlan
        fields = [
            "id", "plan_no", "name", "category", "category_name",
            "status", "status_label", "need_serial", "default_unit",
            "item_count", "method_names", "created_by_name",
            "guide_file_url", "created_at", "updated_at",
        ]

    def get_method_names(self, obj):
        return [m.get_method_display() for m in obj.methods.all()]

    def get_guide_file_url(self, obj):
        if not obj.guide_file:
            return ""
        request = self.context.get("request")
        url = obj.guide_file.url
        return request.build_absolute_uri(url) if request else url


class QcPlanDetailSerializer(serializers.ModelSerializer):
    """详情与保存用：含检验方式与检验项目。"""

    methods = QcPlanMethodSerializer(many=True, required=False)
    items = QcItemSerializer(many=True, required=False)
    category_name = serializers.CharField(source="category.name", default="", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    trigger_labels = serializers.SerializerMethodField()
    guide_file_url = serializers.SerializerMethodField()

    class Meta:
        model = QcPlan
        fields = [
            "id", "plan_no", "name", "category", "category_name",
            "status", "status_label", "need_serial", "default_unit",
            "guide_file", "guide_file_url", "trigger_config", "trigger_labels",
            "remark", "methods", "items", "created_at", "updated_at",
        ]
        extra_kwargs = {
            "guide_file": {"required": False, "allow_null": True},
        }

    def get_trigger_labels(self, obj):
        return {TRIGGER_LABELS.get(k, k): bool(v) for k, v in (obj.trigger_config or {}).items()}

    def get_guide_file_url(self, obj):
        if not obj.guide_file:
            return ""
        request = self.context.get("request")
        url = obj.guide_file.url
        return request.build_absolute_uri(url) if request else url

    def validate_trigger_config(self, value):
        from .constants import TRIGGER_KEYS

        if not isinstance(value, dict):
            raise serializers.ValidationError("触发条件必须是对象")
        unknown = set(value) - set(TRIGGER_KEYS)
        if unknown:
            raise serializers.ValidationError("存在未知的触发条件键：%s" % ", ".join(sorted(unknown)))
        return {k: bool(v) for k, v in value.items()}

    def validate_methods(self, value):
        codes = [m.get("method") for m in value or []]
        if len(codes) != len(set(codes)):
            raise serializers.ValidationError("同一检验方式只能配置一行")
        return value

    def _save_children(self, plan, methods, items):
        """保存子表。采用「整体覆盖」策略：先删后建，保证与前端提交一致。

        注意：质检单若已引用方案项，将来要改成按 id 增量更新；W2 阶段还没有单据引用。
        """
        if methods is not None:
            plan.methods.all().delete()
            for idx, m in enumerate(methods):
                QcPlanMethod.objects.create(
                    plan=plan, method=m["method"], standard=m.get("standard", "SAMPLE"),
                    need_inspector=m.get("need_inspector", True),
                    extra=m.get("extra") or {}, remark=m.get("remark", ""), sort=idx,
                )
        if items is not None:
            plan.items.all().delete()
            for idx, it in enumerate(items):
                QcItem.objects.create(
                    plan=plan, name=it["name"], standard=it["standard"],
                    tool=it.get("tool", ""), methods=it.get("methods") or [],
                    remark=it.get("remark", ""), sort=idx,
                )

    def create(self, validated_data):
        methods = validated_data.pop("methods", [])
        items = validated_data.pop("items", [])
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            validated_data["created_by"] = request.user
        plan = QcPlan.objects.create(**validated_data)
        self._save_children(plan, methods, items)
        return plan

    def update(self, instance, validated_data):
        methods = validated_data.pop("methods", None)
        items = validated_data.pop("items", None)
        for k, v in validated_data.items():
            setattr(instance, k, v)
        instance.save()
        self._save_children(instance, methods, items)
        return instance
