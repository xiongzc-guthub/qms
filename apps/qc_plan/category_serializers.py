"""方案分类维护接口；保留现有分类选项的字段契约。"""
from rest_framework import serializers
from rest_framework.validators import UniqueValidator

from apps.business_codes.serializers import BusinessCodeSerializerMixin

from .models import PlanCategory


class PlanCategoryMaintenanceSerializer(BusinessCodeSerializerMixin, serializers.ModelSerializer):
    plan_count = serializers.SerializerMethodField()

    class Meta:
        model = PlanCategory
        fields = ["id", "name", "code", "sort", "is_active", "plan_count"]
        extra_kwargs = {
            "name": {
                "validators": [UniqueValidator(
                    queryset=PlanCategory.objects.all(), message="分类名称已存在",
                )],
                "error_messages": {"blank": "请输入分类名称", "required": "请输入分类名称"},
            },
        }

    def get_plan_count(self, obj) -> int:
        # 列表使用聚合后的结果；新建返回的实例还没有聚合值。
        count = getattr(obj, "plan_count", None)
        return obj.plans.count() if count is None else count
