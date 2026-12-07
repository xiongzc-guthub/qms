from rest_framework import serializers

from apps.business_codes.serializers import BusinessCodeSerializerMixin

from .models import QcItemLibrary


class QcItemLibraryListSerializer(serializers.ModelSerializer):
    """列表用：字段精简，带中文标签与创建人姓名。"""

    value_type_label = serializers.CharField(source="get_value_type_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    created_by_name = serializers.CharField(source="created_by.name", default="", read_only=True)

    class Meta:
        model = QcItemLibrary
        fields = [
            "id", "code", "name", "category", "standard", "tool",
            "value_type", "value_type_label",
            "lower_limit", "upper_limit", "unit",
            "is_key", "status", "status_label",
            "created_by_name", "created_at", "updated_at",
        ]


class QcItemLibraryDetailSerializer(BusinessCodeSerializerMixin, serializers.ModelSerializer):
    """详情与保存用：全字段。"""

    value_type_label = serializers.CharField(source="get_value_type_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    created_by_name = serializers.CharField(source="created_by.name", default="", read_only=True)

    class Meta:
        model = QcItemLibrary
        fields = [
            "id", "code", "name", "category", "status", "status_label",
            "standard", "tool", "method",
            "value_type", "value_type_label",
            "upper_limit", "lower_limit", "unit",
            "is_key", "remark",
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = ["created_by"]

    def validate_code(self, value):
        """编码去掉首尾空格，避免「 ITEM-0001」这种隐形重复。"""
        return (value or "").strip()

    def validate_name(self, value):
        return (value or "").strip()

    def validate(self, attrs):
        """上下限交叉校验。

        下限大于上限一定是录错了，直接拒绝，不要等到录入检验结果时才发现。
        只有数值型才校验；文本型、选项型的上下限一律要求为空。
        """
        value_type = attrs.get(
            "value_type", getattr(self.instance, "value_type", "NUMERIC")
        )
        upper = attrs.get("upper_limit", getattr(self.instance, "upper_limit", None))
        lower = attrs.get("lower_limit", getattr(self.instance, "lower_limit", None))

        if value_type != "NUMERIC":
            if upper is not None or lower is not None:
                raise serializers.ValidationError(
                    {"upper_limit": "只有数值型项目才允许填写上/下限"}
                )
            return attrs

        if upper is not None and lower is not None and lower > upper:
            raise serializers.ValidationError({"lower_limit": "下限不能大于上限"})
        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            validated_data["created_by"] = request.user
        return super().create(validated_data)