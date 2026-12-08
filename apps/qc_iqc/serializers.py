from django.db import transaction
from rest_framework import serializers

from apps.business_codes.serializers import BusinessCodeSerializerMixin
from apps.masterdata.models import Material
from apps.qc_config.models import CheckMethod, InspectionCategory

from .models import IqcContent, IqcContentGroup, IqcMaterialAttribute, IqcSamplingRatio


class IqcDefinitionSerializer(BusinessCodeSerializerMixin, serializers.ModelSerializer):
    material_name = serializers.CharField(source="material.name", read_only=True, allow_null=True)
    material_code = serializers.CharField(source="material.code", read_only=True, allow_null=True)
    reference_rules = {"material": ("status", "ENABLED")}
    unique_fields = ()
    duplicate_message = "该配置已存在。"

    @staticmethod
    def _check_dedicated_category(attrs, instance=None):
        # 同时覆盖独立组、比例和旧接口隐式建组；与专用类别分配串行。
        category = attrs.get('category')
        if category is None:
            return
        from apps.qc_order.models import ProductionReturnCategory, SalesReturnCategory, ShipmentCategory, TransferCategory

        category = InspectionCategory.objects.select_for_update().get(pk=category.pk)
        if category.pk == getattr(instance, 'category_id', None):
            return  # 允许历史引用留在原处。
        if category.work_type not in ('', 'INCOMING') or any(
            model.objects.filter(inspection_category=category).exists()
            for model in (ShipmentCategory, TransferCategory, SalesReturnCategory, ProductionReturnCategory)
        ):
            raise serializers.ValidationError({'category': '其他作业类型的专用类别不能用于来料检验。'})

    @transaction.atomic
    def create(self, validated_data):
        self._check_dedicated_category(validated_data)
        return super().create(validated_data)

    @transaction.atomic
    def update(self, instance, validated_data):
        self._check_dedicated_category(validated_data, instance)
        return super().update(instance, validated_data)

    def checks_unique_selection(self, selection):
        return True

    @staticmethod
    def reference_errors(attrs, rules, instance=None):
        errors = {}
        for field, (state_field, allowed) in rules.items():
            obj = attrs.get(field)
            if obj is not None and obj.pk != getattr(instance, f"{field}_id", None) and getattr(obj, state_field) != allowed:
                errors[field] = "请选择已启用的记录；未启用记录仅可保留已有引用。"
        return errors

    def validate(self, attrs):
        errors = self.reference_errors(attrs, self.reference_rules, self.instance)
        if errors:
            raise serializers.ValidationError(errors)

        # DRF 的默认联合唯一性校验会跳过 NULL，这里统一处理专用/通用配置和 PATCH。
        selection = {
            field: attrs[field] if field in attrs else getattr(self.instance, field, None)
            for field in self.unique_fields
        }
        if self.checks_unique_selection(selection):
            matches = self.Meta.model.objects.filter(**selection)
            if self.instance is not None:
                matches = matches.exclude(pk=self.instance.pk)
            if matches.exists():
                raise serializers.ValidationError(self.duplicate_message)
        return super().validate(attrs)


class IqcContentGroupSerializer(IqcDefinitionSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    check_method_name = serializers.CharField(source="check_method.name", read_only=True)
    reference_rules = {
        **IqcDefinitionSerializer.reference_rules, "category": ("is_active", True),
        "check_method": ("is_active", True),
    }
    unique_fields = ("material", "category", "check_method")
    duplicate_message = "该物料（或通用范围）、检验类别与检查方法的组合已配置。"

    class Meta:
        model = IqcContentGroup
        fields = [
            "id", "code", "material", "material_name", "material_code", "category", "category_name",
            "check_method", "check_method_name", "remark", "is_required", "is_active", "created_at", "updated_at",
        ]
        validators = []


class IqcContentSerializer(IqcDefinitionSerializer):
    material = serializers.PrimaryKeyRelatedField(queryset=Material.objects.all(), required=False, allow_null=True)
    category = serializers.PrimaryKeyRelatedField(queryset=InspectionCategory.objects.all(), required=False)
    check_method = serializers.PrimaryKeyRelatedField(queryset=CheckMethod.objects.all(), required=False)
    category_name = serializers.CharField(source="category.name", read_only=True)
    check_method_name = serializers.CharField(source="check_method.name", read_only=True)
    value_type_label = serializers.CharField(source="get_value_type_display", read_only=True)
    snapshot_fields = {
        "item_name": "name", "value_type": "value_type", "tool": "tool", "standard": "standard",
        "upper_limit": "upper_limit", "lower_limit": "lower_limit", "unit": "unit", "is_key": "is_key",
    }
    effective_inspection_requirement = serializers.CharField(read_only=True)
    enabled_at = serializers.DateTimeField(required=False, allow_null=True, format="iso-8601")
    reference_rules = {"item": ("status", "ENABLED"), "group": ("is_active", True)}
    unique_fields = ("group", "item")
    duplicate_message = "该来料检验配置已包含此点检项目。"

    def validate(self, attrs):
        old_group = self.instance.group if self.instance is not None else None
        legacy = {field: attrs.pop(field) for field in IqcContentGroupSerializer.unique_fields if field in attrs}
        group = attrs.get("group")
        if group is not None:
            for field, obj in legacy.items():
                if getattr(group, field) != obj:
                    raise serializers.ValidationError({field: "该字段与所选来料检验配置不一致。"})
        elif not legacy and old_group is not None:
            group = old_group
        elif legacy:
            selection = {field: legacy.get(field, getattr(old_group, field, None)) for field in IqcContentGroupSerializer.unique_fields}
            missing = {field: "请选择此字段或直接传入 group。" for field in ("category", "check_method") if selection[field] is None}
            if missing:
                raise serializers.ValidationError(missing)
            group = IqcContentGroup.objects.filter(**selection).first()
            if group is None:
                self._legacy_selection = selection
        else:
            raise serializers.ValidationError({"group": "请选择来料检验内容配置。"})

        if group is not None:
            attrs["group"] = group
        if group is None or group != old_group:
            # 换组或新建时不能通过组合写入绕过停用引用校验。
            rules = IqcContentGroupSerializer.reference_rules
            references = self._legacy_selection if group is None else {field: getattr(group, field) for field in rules}
            errors = self.reference_errors(references, rules)
            errors.update(self.reference_errors(attrs, self.reference_rules, self.instance))
            if errors:
                raise serializers.ValidationError(errors)
        return self._validate_snapshot(super().validate(attrs))

    def checks_unique_selection(self, selection):
        # 直接定义的项目由自身编码区分；旧接口仍禁止同组重复链接同一库项目。
        return selection["item"] is not None and selection["group"] is not None

    def _validate_snapshot(self, attrs):
        old_item_id = getattr(self.instance, "item_id", None)
        if "item" in attrs:
            item = attrs["item"]
            if item is not None and item.pk != old_item_id:
                attrs["item_code"] = item.code
                for field, source in self.snapshot_fields.items():
                    attrs.setdefault(field, getattr(item, source))
            elif item is None:
                attrs["item_code"] = None

        name = attrs.get("item_name", getattr(self.instance, "item_name", ""))
        if not name.strip():
            raise serializers.ValidationError({"item_name": "请填写点检项目名称。"})

        # 旧数据的快照原样保留；只在新增或修改判定范围时检查数值边界。
        range_fields = {"value_type", "lower_limit", "upper_limit"}
        if self.instance is None or range_fields.intersection(attrs):
            kind = attrs.get("value_type", getattr(self.instance, "value_type", "NUMERIC"))
            lower = attrs.get("lower_limit", getattr(self.instance, "lower_limit", None))
            upper = attrs.get("upper_limit", getattr(self.instance, "upper_limit", None))
            if kind == "NUMERIC" and lower is not None and upper is not None and lower > upper:
                raise serializers.ValidationError({"upper_limit": "上限不能小于下限。"})
        return attrs

    def _ensure_group(self, validated_data):
        if "group" not in validated_data:
            selection = self._legacy_selection
            group = IqcContentGroupSerializer(data={field: obj.pk if obj is not None else None for field, obj in selection.items()})
            group.is_valid(raise_exception=True)
            validated_data["group"] = group.save()

    def create(self, validated_data):
        self._ensure_group(validated_data)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        self._ensure_group(validated_data)
        return super().update(instance, validated_data)

    class Meta:
        model = IqcContent
        fields = [
            "id", "code", "group", "material", "material_name", "material_code", "category", "category_name",
            "check_method", "check_method_name", "item", "item_name", "item_code", "inspection_requirement",
            "effective_inspection_requirement", "value_type", "value_type_label", "tool", "standard", "upper_limit",
            "lower_limit", "unit", "is_key", "enabled_at", "is_active", "created_at", "updated_at",
        ]
        extra_kwargs = {"group": {"required": False}, "item_name": {"required": False}, "item_code": {"read_only": True}}
        validators = []


class IqcSamplingRatioSerializer(IqcDefinitionSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    reference_rules = {**IqcDefinitionSerializer.reference_rules, "category": ("is_active", True)}
    unique_fields = ("material", "category")
    duplicate_message = "该物料与检验类别已配置抽检比例；每个检验类别也只能有一条通用规则。"

    class Meta:
        model = IqcSamplingRatio
        fields = [
            "id", "code", "material", "material_name", "material_code", "category", "category_name",
            "ratio_percent", "aql_mark", "is_active", "created_at", "updated_at",
        ]
        validators = []


class IqcMaterialAttributeSerializer(IqcDefinitionSerializer):
    unique_fields = ("material", "name")
    duplicate_message = "该物料已有同名检验属性。"

    class Meta:
        model = IqcMaterialAttribute
        fields = ["id", "code", "material", "material_name", "material_code", "name", "remark", "is_active", "created_at", "updated_at"]
        validators = []
