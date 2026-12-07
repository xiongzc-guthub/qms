"""缺陷原因库的序列化器。"""
from rest_framework import serializers

from apps.business_codes.serializers import BusinessCodeSerializerMixin

from .models import DefectCategory, DefectReason


class DefectCategorySerializer(BusinessCodeSerializerMixin, serializers.ModelSerializer):
    """缺陷分类：树形节点。

    reason_count 统计的是「直接挂在该分类下」的缺陷原因数量，
    不含下级分类的数量，这样前端树上每个节点的数字加起来等于总数，不会重复计数。
    """

    reason_count = serializers.IntegerField(source="reasons.count", read_only=True)

    class Meta:
        model = DefectCategory
        fields = [
            "id", "name", "code", "parent", "path_name", "level",
            "sort", "is_active", "remark", "reason_count",
            "created_at", "updated_at",
        ]
        read_only_fields = ["path_name", "level", "created_at", "updated_at"]

    def validate_name(self, value):
        value = (value or "").strip()
        if not value:
            raise serializers.ValidationError("分类名称不能为空")
        return value

    def validate_parent(self, value):
        """禁止把分类挂到自己或自己的子孙下面，否则树会成环。

        做法与 apps/masterdata/serializers.py 里的 MaterialCategorySerializer 一致：
        从目标上级开始逐级往上找父节点，若途中遇到「自己」说明目标上级就在自己的子树里。
        加 50 层深度上限，防止脏数据成环导致死循环。
        """
        if value is None:
            return value
        inst = self.instance
        if inst and value.pk == inst.pk:
            raise serializers.ValidationError("上级分类不能是自己")
        node = value
        depth = 0
        while node is not None and depth < 50:
            if inst and node.pk == inst.pk:
                raise serializers.ValidationError("上级分类不能是自己的下级")
            node = node.parent
            depth += 1
        return value


class DefectReasonListSerializer(serializers.ModelSerializer):
    """列表用：字段精简，带中文标签与分类路径。"""

    severity_label = serializers.CharField(source="get_severity_display", read_only=True)
    category_name = serializers.CharField(source="category.path_name", default="", read_only=True)
    created_by_name = serializers.CharField(source="created_by.name", default="", read_only=True)

    class Meta:
        model = DefectReason
        fields = [
            "id", "code", "name", "category", "category_name",
            "severity", "severity_label", "responsible_dept",
            "is_active", "created_by_name", "created_at", "updated_at",
        ]


class DefectReasonDetailSerializer(BusinessCodeSerializerMixin, serializers.ModelSerializer):
    """详情与保存用：全字段。"""

    severity_label = serializers.CharField(source="get_severity_display", read_only=True)
    category_name = serializers.CharField(source="category.path_name", default="", read_only=True)
    created_by_name = serializers.CharField(source="created_by.name", default="", read_only=True)

    class Meta:
        model = DefectReason
        fields = [
            "id", "code", "name", "category", "category_name",
            "severity", "severity_label",
            "description", "cause_analysis", "responsible_dept", "suggest_action",
            "is_active", "remark",
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = ["created_by", "created_at", "updated_at"]

    def validate_code(self, value):
        value = (value or "").strip()
        if not value:
            raise serializers.ValidationError("缺陷编码不能为空")
        return value

    def validate_name(self, value):
        value = (value or "").strip()
        if not value:
            raise serializers.ValidationError("缺陷名称不能为空")
        return value

    def create(self, validated_data):
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            validated_data["created_by"] = request.user
        return super().create(validated_data)