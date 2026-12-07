from django.db import transaction
from rest_framework import serializers

from .constants import METHOD_CHOICES, TRIGGER_LABELS
from apps.business_codes.serializers import BusinessCodeSerializerMixin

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
    id = serializers.IntegerField(required=False, min_value=1)
    item_library_code = serializers.CharField(source="item_library.code", read_only=True, allow_null=True)
    methods = serializers.ListField(child=serializers.ChoiceField(choices=METHOD_CHOICES), required=False)

    class Meta:
        model = QcItem
        fields = ["id", "item_library", "item_library_code", "name", "standard", "tool", "methods", "remark", "sort"]
        extra_kwargs = {
            "name": {"required": False},
            "standard": {"required": False},
        }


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


class QcPlanDetailSerializer(BusinessCodeSerializerMixin, serializers.ModelSerializer):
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

    def validate_category(self, category):
        if (category is not None and not category.is_active
                and (self.instance is None or category.pk != self.instance.category_id)):
            raise serializers.ValidationError("不能选用已停用的方案分类")
        return category

    def validate_items(self, items):
        # 嵌套序列化器本身没有实例，由方案校验行归属并区分原引用和新引用。
        existing = {item.pk: item for item in self.instance.items.all()} if self.instance else {}
        seen = set()
        errors = []
        for item in items:
            error = {}
            item_id = item.get("id")
            old = existing.get(item_id)
            if item_id is not None:
                if old is None:
                    error["id"] = "该检验项目行不属于当前方案"
                elif item_id in seen:
                    error["id"] = "同一检验项目行不能重复提交"
                seen.add(item_id)
            library = item.get("item_library")
            if library is not None and (old is None or library.pk != old.item_library_id):
                if library.status != "ENABLED":
                    error["item_library"] = "只能新增或改绑到已启用的检验项目"
                else:
                    # 只在新绑定时取默认快照；保留原绑定不会自动刷新标准。
                    for field in ("name", "standard", "tool"):
                        item.setdefault(field, getattr(library, field))
            elif old is None and library is None:
                for field in ("name", "standard"):
                    if field not in item:
                        error[field] = "手录检验项目时此字段必填"
            errors.append(error)
        if any(errors):
            raise serializers.ValidationError(errors)
        return items

    def _save_children(self, plan, methods, items):
        """列表仍是全量清单，但已有项目按 id 更新，避免重建导致丢失身份。"""
        if methods is not None:
            plan.methods.all().delete()
            for idx, m in enumerate(methods):
                QcPlanMethod.objects.create(
                    plan=plan, method=m["method"], standard=m.get("standard", "SAMPLE"),
                    need_inspector=m.get("need_inspector", True),
                    extra=m.get("extra") or {}, remark=m.get("remark", ""), sort=idx,
                )
        if items is not None:
            existing = {item.pk: item for item in QcItem.objects.filter(plan=plan)}
            for idx, it in enumerate(items):
                changes = {key: value for key, value in it.items() if key != "id"}
                changes["sort"] = idx
                item_id = it.get("id")
                if item_id is None:
                    QcItem.objects.create(plan=plan, **changes)
                else:
                    item = existing.pop(item_id, None)
                    if item is None:
                        raise serializers.ValidationError({"items": "方案检验项目已变更，请刷新后重试"})
                    for key, value in changes.items():
                        setattr(item, key, value)
                    item.save(update_fields=list(changes))
            if existing:
                QcItem.objects.filter(plan=plan, pk__in=existing).delete()
            getattr(plan, "_prefetched_objects_cache", {}).pop("items", None)

    @transaction.atomic
    def create(self, validated_data):
        methods = validated_data.pop("methods", [])
        items = validated_data.pop("items", [])
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            validated_data["created_by"] = request.user
        plan = QcPlan.objects.create(**validated_data)
        self._save_children(plan, methods, items)
        return plan

    @transaction.atomic
    def update(self, instance, validated_data):
        methods = validated_data.pop("methods", None)
        items = validated_data.pop("items", None)
        for k, v in validated_data.items():
            setattr(instance, k, v)
        instance.save()
        self._save_children(instance, methods, items)
        return instance
