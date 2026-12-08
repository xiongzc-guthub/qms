from rest_framework import serializers

from apps.business_codes.serializers import BusinessCodeSerializerMixin

from .mes_product import MES_INDEX_FIELDS
from .models import Material, MaterialCategory


class MaterialCategorySerializer(BusinessCodeSerializerMixin, serializers.ModelSerializer):
    material_count = serializers.IntegerField(source="materials.count", read_only=True)

    class Meta:
        model = MaterialCategory
        fields = [
            "id", "name", "code", "parent", "path_name", "level",
            "sort", "is_active", "remark", "material_count",
        ]
        read_only_fields = ["path_name", "level"]

    def validate_parent(self, value):
        """禁止把分类挂到自己或自己的子孙下面，否则树会成环。"""
        if value is None:
            return value
        inst = self.instance
        if inst and value.pk == inst.pk:
            raise serializers.ValidationError("上级分类不能是自己")
        # 逐级向上查，若遇到自己说明成了环
        node = value
        depth = 0
        while node is not None and depth < 50:
            if inst and node.pk == inst.pk:
                raise serializers.ValidationError("上级分类不能是自己的下级")
            node = node.parent
            depth += 1
        return value


class MaterialListSerializer(serializers.ModelSerializer):
    """列表用：字段精简，带中文标签与分类路径。"""

    material_type_label = serializers.CharField(source="get_material_type_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    category_name = serializers.CharField(source="category.path_name", default="", read_only=True)
    default_plan_name = serializers.CharField(source="default_plan.name", default="", read_only=True)
    created_by_name = serializers.CharField(source="created_by.name", default="", read_only=True)

    class Meta:
        model = Material
        fields = [
            "id", "code", "name", "material_type", "material_type_label",
            "spec", "category", "category_name", "unit",
            "is_free_pass", "is_key_part", "need_serial", "aql_level",
            "status", "status_label", "default_plan_name",
            "created_by_name", "created_at", "updated_at", *MES_INDEX_FIELDS,
        ]
        read_only_fields = MES_INDEX_FIELDS


class MaterialDetailSerializer(BusinessCodeSerializerMixin, serializers.ModelSerializer):
    """详情与保存用：全字段。"""

    material_type_label = serializers.CharField(source="get_material_type_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    category_name = serializers.CharField(source="category.path_name", default="", read_only=True)
    created_by_name = serializers.CharField(source="created_by.name", default="", read_only=True)

    class Meta:
        model = Material
        fields = [
            "id", "code", "name", "material_type", "material_type_label",
            "spec", "drawing_no", "category", "category_name", "brand",
            "unit", "unit_convert", "net_weight", "gross_weight",
            "is_free_pass", "is_key_part", "need_serial", "aql_level",
            "shelf_life_days", "default_plan",
            "status", "status_label", "effective_date", "expire_date", "remark",
            "created_by", "created_by_name", "created_at", "updated_at", *MES_INDEX_FIELDS, "mes_definition",
        ]
        read_only_fields = ["created_by", *MES_INDEX_FIELDS, "mes_definition"]

    def validate_code(self, value):
        return value.strip()

    def validate(self, attrs):
        """锁定 MES 物料身份，并检查有效期。"""
        if self.instance and self.instance.mes_source_id and attrs.get("code", self.instance.code) != self.instance.code:
            raise serializers.ValidationError({"code": "MES 来源物料的编码不可修改。"})
        eff = attrs.get("effective_date", getattr(self.instance, "effective_date", None))
        exp = attrs.get("expire_date", getattr(self.instance, "expire_date", None))
        if eff and exp and exp < eff:
            raise serializers.ValidationError({"expire_date": "失效日期不能早于生效日期"})
        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            validated_data["created_by"] = request.user
        return super().create(validated_data)
