"""过往引用仍可读和停用；新引用或重新启用时校验有效性。"""
from django.db.models import CharField, Value
from django.db.models.functions import Lower, Trim
from rest_framework import serializers

from apps.business_codes.serializers import BusinessCodeSerializerMixin
from apps.qc_config.models import InspectionCategory

from .models import (
    GROUP_SCOPE_FIELDS, SCOPE_FIELDS, PqcCategorySetting, PqcControlPlan,
    PqcInspectionContent, PqcInspectionContentGroup, missing_required_process_step,
)


COMMON_FIELDS = ("id", "code", "remark", "is_active", "is_effective", "created_at", "updated_at")
SCOPE_DISPLAY_FIELDS = (
    "material_name", "material_code", "process_step_name", "inspection_category_name",
)


def scope_display_name(obj):
    material = obj.material.code if obj.material_id else "通用"
    parts = [material]
    if obj.process_step_id is not None:
        parts.append(obj.process_step.name)
    parts.append(obj.inspection_category.name)
    if isinstance(obj, PqcInspectionContent):
        parts.append(f"{obj.legacy_item_code} {obj.item_name}" if obj.legacy_item_code else obj.item_name)
    return " / ".join(parts)


def is_enabled(obj):
    if obj is None:  # 通用范围
        return True
    if hasattr(obj, "is_active"):
        return obj.is_active
    return obj.status == "ENABLED"


class PqcSerializer(BusinessCodeSerializerMixin, serializers.ModelSerializer):
    is_effective = serializers.BooleanField(read_only=True)

    def value(self, attrs, field, default=None):
        if field in attrs:
            return attrs[field]
        return getattr(self.instance, field, default)

    def reactivating(self, attrs):
        return self.instance is not None and not self.instance.is_active and attrs.get("is_active") is True

    def relation_changed(self, attrs, field):
        return self.instance is None or (
            field in attrs and getattr(self.instance, f"{field}_id") != getattr(attrs[field], "pk", None)
        )

    def unique(self, criteria, message):
        queryset = self.Meta.model.objects.filter(**criteria)
        if self.instance is not None:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise serializers.ValidationError(message)


class ScopeDisplaySerializer(serializers.ModelSerializer):
    display_name = serializers.SerializerMethodField()
    material_name = serializers.CharField(source="material.name", read_only=True, allow_null=True)
    material_code = serializers.CharField(source="material.code", read_only=True, allow_null=True)
    process_step_name = serializers.CharField(source="process_step.name", read_only=True, allow_null=True)
    inspection_category_name = serializers.CharField(source="inspection_category.name", read_only=True)

    def get_display_name(self, obj) -> str:
        return scope_display_name(obj)


def lock_categories(ids):
    return {
        row.pk: row for row in InspectionCategory.objects.select_for_update().filter(pk__in=ids).order_by("pk")
    }


def validate_required_process_step(category, step):
    if missing_required_process_step(category, getattr(step, "pk", None)):
        raise serializers.ValidationError({"process_step": "过程检类别必须选择工序。"})


def validate_content_category(category):
    if not category.work_type or category.work_type == InspectionCategory.WorkType.INCOMING:
        raise serializers.ValidationError({"inspection_category": "请选择已分配为非来料检验作业的类别。"})


class PqcScopeSerializer(PqcSerializer, ScopeDisplaySerializer):
    unique_message = "此产品、工序和类别的配置已存在，请修改已有记录。"

    def validate_scope(self, attrs):
        relation_changes = {field for field in SCOPE_FIELDS if self.relation_changed(attrs, field)}
        active_fields = relation_changes | {
            field for field in ("check_method",) if field in self.fields and self.relation_changed(attrs, field)
        }
        if relation_changes or self.reactivating(attrs):
            active_fields.update(SCOPE_FIELDS)
            if "check_method" in self.fields:
                active_fields.add("check_method")
        errors = {
            field: "该选项未启用，不能新绑定或重新启用。"
            for field in active_fields
            if not is_enabled(self.value(attrs, field))
        }
        if errors:
            raise serializers.ValidationError(errors)
        if 'inspection_category' in relation_changes:
            from apps.qc_order.models import ShipmentCategory, TransferCategory, SalesReturnCategory, ProductionReturnCategory

            current_id = getattr(self.instance, 'inspection_category_id', None)
            target_id = self.value(attrs, 'inspection_category').pk
            ids = {pk for pk in (current_id, target_id) if pk is not None}
            categories = self._locked_categories if hasattr(self, '_locked_categories') else (
                lock_categories(ids) if self.context.get('lock_scope') else InspectionCategory.objects.in_bulk(ids)
            )
            if target_id not in categories:
                raise serializers.ValidationError({'inspection_category': '检验类别已删除，请重新选择。'})
            assigned = {
                pk: model
                for model in (ShipmentCategory, TransferCategory, SalesReturnCategory, ProductionReturnCategory)
                for pk in model.objects.filter(inspection_category_id__in=ids).values_list('inspection_category_id', flat=True)
            }
            old_owner = getattr(categories.get(current_id), 'work_type', '')
            new_owner = categories[target_id].work_type
            if (current_id is not None and (assigned.get(current_id) != assigned.get(target_id) or old_owner != new_owner)):
                raise serializers.ValidationError({'inspection_category': '不能在不同作业类型间迁移已有标准，请新建检验内容。'})
            if isinstance(self, PqcCategorySettingSerializer) and (
                target_id in assigned or new_owner not in ('', InspectionCategory.WorkType.PROCESS)
            ):
                raise serializers.ValidationError({'inspection_category': '过程检验类别配置不能引用其他作业类型的类别。'})
        if self.instance is not None and relation_changes and self.instance.control_plans.exists():
            raise serializers.ValidationError("该记录已被控制计划引用，不能修改适用范围，请新建配置。")
        return relation_changes

    def validate(self, attrs):
        if self.validate_scope(attrs):
            self.unique({field: self.value(attrs, field) for field in SCOPE_FIELDS}, self.unique_message)
        return super().validate(attrs)


class PqcInspectionContentGroupSerializer(ScopeDisplaySerializer):
    check_method_name = serializers.CharField(source="check_method.name", read_only=True)
    inspection_category_work_type = serializers.CharField(source="inspection_category.work_type", read_only=True)
    item_count = serializers.SerializerMethodField()

    class Meta:
        model = PqcInspectionContentGroup
        validators = []
        fields = (
            "id", *GROUP_SCOPE_FIELDS, *SCOPE_DISPLAY_FIELDS, "check_method_name", "display_name",
            "inspection_category_work_type", "item_count", "created_at", "updated_at",
        )

    def get_display_name(self, obj) -> str:
        return f"{scope_display_name(obj)} / {obj.check_method.name}"

    def get_item_count(self, obj) -> int:
        return obj.item_count if hasattr(obj, "item_count") else obj.contents.count()

    def validate(self, attrs):
        selection = {field: attrs.get(field, getattr(self.instance, field, None)) for field in GROUP_SCOPE_FIELDS}
        category = selection["inspection_category"]
        if self.context.get("lock_scope"):
            category_ids = {category.pk}
            if self.instance is not None:
                category_ids.add(self.instance.inspection_category_id)
            category = lock_categories(category_ids).get(category.pk)
            if category is None:
                raise serializers.ValidationError({"inspection_category": "检验类别已删除，请重新选择。"})
            selection["inspection_category"] = category
            if "inspection_category" in attrs:
                attrs["inspection_category"] = category
            if self.instance is not None:
                locked = PqcInspectionContentGroup.objects.select_for_update().filter(pk=self.instance.pk).first()
                if locked is None or any(
                    getattr(locked, f"{field}_id") != getattr(self.instance, f"{field}_id")
                    for field in GROUP_SCOPE_FIELDS
                ):
                    raise serializers.ValidationError({"group": "检验内容配置组已变更，请刷新后重试。"})
        validate_required_process_step(category, selection["process_step"])
        if self.instance is not None and all(
            getattr(value, "pk", None) == getattr(self.instance, f"{field}_id") for field, value in selection.items()
        ):
            return attrs
        if self.instance is not None and self.instance.contents.exists():
            raise serializers.ValidationError({"group": "该配置组已有检验项目，不能修改范围或检查方法，请新建配置组。"})
        validate_content_category(category)
        errors = {field: "请选择已启用的选项。" for field, value in selection.items() if not is_enabled(value)}
        if errors:
            raise serializers.ValidationError(errors)
        if PqcInspectionContentGroup.objects.filter(**selection).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise serializers.ValidationError({"group": "该物料、工序、检验类别和检查方法的组合已存在。"})
        return attrs


LOCAL_ITEM_FIELDS = ("item_name", "value_type", "tool", "standard", "upper_limit", "lower_limit", "unit", "is_key")
REQUIRED_ITEM_FIELDS = ("item_name", "value_type", "standard")


class PqcInspectionContentSerializer(PqcScopeSerializer):
    item_library_name = serializers.SerializerMethodField()
    item_library_code = serializers.SerializerMethodField()
    check_method_name = serializers.CharField(source="check_method.name", read_only=True)
    effective_standard = serializers.CharField(read_only=True)

    class Meta:
        model = PqcInspectionContent
        validators = []
        # 手工建立时必填，但旧库 ID 调用允许从库一次性复制后补齐。
        extra_kwargs = {
            field: {"required": False} for field in (*REQUIRED_ITEM_FIELDS, *GROUP_SCOPE_FIELDS, "group")
        }
        fields = (
            *COMMON_FIELDS, "group", *SCOPE_FIELDS, *SCOPE_DISPLAY_FIELDS, "display_name", *LOCAL_ITEM_FIELDS,
            "item_library", "item_library_name", "item_library_code", "check_method", "check_method_name",
            "standard_override", "effective_standard", "sort_order",
        )

    def get_item_library_name(self, obj) -> str | None:
        return obj.item_name if obj.item_library_id is not None else None

    def get_item_library_code(self, obj) -> str | None:
        return obj.legacy_item_code or None

    def validate_group_binding(self, attrs):
        group = attrs.get("group")
        supplied = {field: attrs[field] for field in GROUP_SCOPE_FIELDS if field in attrs}
        if group is not None:
            selection = {field: getattr(group, field) for field in GROUP_SCOPE_FIELDS}
            for field, value in supplied.items():
                if value != selection[field]:
                    raise serializers.ValidationError({field: "该字段与所选检验内容配置组不一致。"})
        else:
            selection = {field: self.value(attrs, field) for field in GROUP_SCOPE_FIELDS}
        missing = {
            field: "请选择此项，或直接传入 group。"
            for field in ("inspection_category", "check_method") if selection[field] is None
        }
        if missing:
            raise serializers.ValidationError(missing)
        changed = self.instance is None or any(
            getattr(value, "pk", None) != getattr(self.instance, f"{field}_id") for field, value in selection.items()
        )
        if not changed:
            validate_required_process_step(selection["inspection_category"], selection["process_step"])
            if group is not None and group.pk != self.instance.group_id:
                raise serializers.ValidationError({"group": "检验内容配置组已变更，请刷新后重试。"})
            return attrs
        category_id = selection["inspection_category"].pk
        old_category_id = getattr(self.instance, "inspection_category_id", None)
        ids = {pk for pk in (old_category_id, category_id) if pk is not None}
        lock = self.context.get("lock_scope")
        self._locked_categories = lock_categories(ids) if lock else InspectionCategory.objects.in_bulk(ids)
        if category_id not in self._locked_categories:
            raise serializers.ValidationError({"inspection_category": "检验类别已删除，请重新选择。"})
        selection["inspection_category"] = self._locked_categories[category_id]
        validate_content_category(selection["inspection_category"])
        validate_required_process_step(selection["inspection_category"], selection["process_step"])
        if group is not None:
            if lock:
                group = PqcInspectionContentGroup.objects.select_for_update().filter(pk=group.pk).first()
            if group is None or any(
                getattr(value, "pk", None) != getattr(group, f"{field}_id") for field, value in selection.items()
            ):
                raise serializers.ValidationError({"group": "检验内容配置组已变更，请刷新后重试。"})
            attrs["group"] = group
        else:
            self._legacy_group_selection = selection
        attrs.update(selection)
        return attrs

    def _ensure_group(self, validated_data):
        selection = getattr(self, "_legacy_group_selection", None)
        if selection is not None:
            group, _ = PqcInspectionContentGroup.objects.get_or_create(**selection)
            validated_data["group"] = group

    def create(self, validated_data):
        self._ensure_group(validated_data)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        self._ensure_group(validated_data)
        return super().update(instance, validated_data)

    def validate(self, attrs):
        attrs = self.validate_group_binding(attrs)
        scope_changed = self.validate_scope(attrs)
        if self.relation_changed(attrs, "item_library"):
            if self.instance is not None and self.instance.control_plans.exists():
                raise serializers.ValidationError({"item_library": "该内容已被控制计划引用，不能修改来源项目。"})
            library = attrs.get("item_library")
            if library is not None:
                if not is_enabled(library):
                    raise serializers.ValidationError({"item_library": "来源项目未启用，不能新绑定。"})
                attrs["legacy_item_code"] = library.code
                for field in LOCAL_ITEM_FIELDS:
                    if field == "standard" and attrs.get("standard_override") and field not in attrs:
                        continue
                    attrs.setdefault(field, getattr(library, "name" if field == "item_name" else field))
            else:
                attrs["legacy_item_code"] = ""

        # 兼容仅提交旧覆写字段的调用；不再回读实时项目库。
        if attrs.get("standard_override") and "standard" not in attrs:
            attrs["standard"] = attrs["standard_override"]

        if self.instance is None:
            missing = {field: "请输入此项。" for field in REQUIRED_ITEM_FIELDS if not attrs.get(field)}
            if missing:
                raise serializers.ValidationError(missing)

        if self.instance is None or {"value_type", "lower_limit", "upper_limit"}.intersection(attrs):
            lower, upper = self.value(attrs, "lower_limit"), self.value(attrs, "upper_limit")
            if self.value(attrs, "value_type") == "NUMERIC" and lower is not None and upper is not None and lower > upper:
                raise serializers.ValidationError({"lower_limit": "检验下限不能大于上限。"})

        if self.instance is not None and "item_name" in attrs and self.initial_data.get("item_name") == self.instance.item_name:
            # 完整提交原记录时，不把旧名称的边缘空白当作主动重命名。
            attrs["item_name"] = self.instance.item_name
        name = self.value(attrs, "item_name")
        if scope_changed or ("item_name" in attrs and name != self.instance.item_name):
            # 匹配存量重名（包括迁移例外），规范化与数据库唯一索引一致。
            scope = {field: self.value(attrs, field) for field in SCOPE_FIELDS}
            queryset = PqcInspectionContent.objects.filter(**scope).alias(normalized_name=Lower(Trim("item_name")))
            queryset = queryset.filter(normalized_name=Lower(Trim(Value(name, output_field=CharField()))))
            if self.instance is not None:
                queryset = queryset.exclude(pk=self.instance.pk)
            if queryset.exists():
                raise serializers.ValidationError({"item_name": "此产品、工序和类别下已存在同名检验项目。"})
            attrs["legacy_name_conflict"] = False
        return attrs


class PqcCategorySettingSerializer(PqcScopeSerializer):
    class Meta:
        model = PqcCategorySetting
        validators = []
        fields = (*COMMON_FIELDS, *SCOPE_FIELDS, *SCOPE_DISPLAY_FIELDS, "display_name")


class PqcControlPlanSerializer(PqcSerializer):
    material = serializers.IntegerField(source="category_setting.material_id", read_only=True, allow_null=True)
    material_name = serializers.CharField(source="category_setting.material.name", read_only=True, allow_null=True)
    material_code = serializers.CharField(source="category_setting.material.code", read_only=True, allow_null=True)
    process_step = serializers.IntegerField(source="category_setting.process_step_id", read_only=True)
    process_step_name = serializers.CharField(source="category_setting.process_step.name", read_only=True)
    inspection_category = serializers.IntegerField(source="category_setting.inspection_category_id", read_only=True)
    inspection_category_name = serializers.CharField(source="category_setting.inspection_category.name", read_only=True)
    category_setting_name = serializers.CharField(source="category_setting.inspection_category.name", read_only=True)
    content_name = serializers.CharField(source="content.item_name", read_only=True)
    frequency_type_label = serializers.CharField(source="get_frequency_type_display", read_only=True)
    frequency_interval = serializers.IntegerField(min_value=1, max_value=2147483647, required=False)
    sample_size = serializers.IntegerField(min_value=1, max_value=2147483647)

    class Meta:
        model = PqcControlPlan
        validators = []
        fields = (
            *COMMON_FIELDS, *SCOPE_FIELDS, *SCOPE_DISPLAY_FIELDS, "category_setting", "category_setting_name",
            "content", "content_name", "frequency_type", "frequency_type_label", "frequency_interval", "sample_size",
        )

    def validate(self, attrs):
        setting = self.value(attrs, "category_setting")
        content = self.value(attrs, "content")
        binding = self.relation_changed(attrs, "category_setting") or self.relation_changed(attrs, "content")
        if binding or self.reactivating(attrs):
            # API 写操作处于事务内。按固定顺序锁定关联主行，防止校验后其范围被并发改动。
            if self.context.get("lock_scope"):
                locked = {}
                for field, obj in (("category_setting", setting), ("content", content)):
                    current = type(obj).objects.select_for_update().filter(pk=obj.pk).first()
                    if current is None:
                        raise serializers.ValidationError({field: "该配置已删除，请重新选择。"})
                    locked[field] = current
                    if field in attrs:
                        attrs[field] = current
                setting, content = locked["category_setting"], locked["content"]
            errors = {}
            if not setting.is_effective:
                errors["category_setting"] = "只能新绑定有效的检验类别配置。"
            if not content.is_effective:
                errors["content"] = "只能新绑定有效的检验内容。"
            if errors:
                raise serializers.ValidationError(errors)
        if setting.scope != content.scope:
            raise serializers.ValidationError({"content": "检验内容必须与类别配置的产品、工序和类别完全一致。"})

        frequency = self.value(attrs, "frequency_type")
        interval = self.value(attrs, "frequency_interval", 1)
        sample = self.value(attrs, "sample_size")
        if frequency in (PqcControlPlan.Frequency.PER_BATCH, PqcControlPlan.Frequency.PER_SHIFT) and interval != 1:
            raise serializers.ValidationError({"frequency_interval": "每批或每班检验的间隔固定为 1。"})
        if frequency == PqcControlPlan.Frequency.PER_UNITS and sample > interval:
            raise serializers.ValidationError({"sample_size": "抽样量不能大于触发检验的件数。"})
        if binding or ("frequency_type" in attrs and frequency != self.instance.frequency_type):
            self.unique(
                {"category_setting": setting, "content": content, "frequency_type": frequency},
                "此检验内容已存在同一频次类型的控制计划，请修改已有记录。",
            )
        return super().validate(attrs)
