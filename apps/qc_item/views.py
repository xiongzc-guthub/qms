from django.db.models.deletion import ProtectedError
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .constants import (
    CATEGORY_OPTIONS,
    STATUS_CHOICES,
    TOOL_OPTIONS,
    UNIT_OPTIONS,
    VALUE_TYPE_CHOICES,
)
from apps.business_codes.service import next_code as next_business_code

from .models import QcItemLibrary
from .serializers import QcItemLibraryDetailSerializer, QcItemLibraryListSerializer


class QcItemLibraryViewSet(viewsets.ModelViewSet):
    """检验项目库。

    列表返回精简字段，详情返回全字段。
    响应格式与项目其他模块保持一致：{"code": 0, "msg": "", "data": ...}
    """

    permission_classes = [IsAuthenticated]
    filterset_fields = ["status", "value_type", "category", "is_key"]
    search_fields = ["code", "name", "standard", "tool", "category", "remark"]
    ordering_fields = ["id", "code", "name", "created_at", "updated_at"]

    def get_queryset(self):
        return QcItemLibrary.objects.select_related("created_by")

    def get_serializer_class(self):
        if self.action == "list":
            return QcItemLibraryListSerializer
        return QcItemLibraryDetailSerializer

    def list(self, request, *args, **kwargs):
        """列表明细。

        注意：不能在这里再包一层 {"code","msg","data"}。
        因为 apps.core.pagination.StandardPagination 已经把分页结果包成
        {"code":0,"msg":"","data":{records,total,current,pageSize}}，
        再包一层会变成 data.data.records，前端拿不到 records。
        所以列表沿用的就是分页器给出的结构，与物资、方案等模块完全一致。
        """
        return super().list(request, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        data = self.get_serializer(instance).data
        return Response({"code": 0, "msg": "", "data": data})

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        return Response({"code": 0, "msg": "", "data": serializer.data})

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        return Response({"code": 0, "msg": "已保存", "data": serializer.data})

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        label = instance.code_name
        try:
            self.perform_destroy(instance)
        except ProtectedError:
            return Response({"code": 409, "msg": "该检验项目已被质检方案引用，请改为停用"}, status=409)
        return Response({"code": 0, "msg": "已删除「%s」" % label, "data": None})

    @extend_schema(summary="获取下一个可用项目编码", responses=None)
    @action(detail=False, methods=["get"], url_path="next-code")
    def next_code(self, request):
        """前端新增时自动填入编码，用户仍可修改。"""
        return Response({
            "code": 0,
            "msg": "",
            "data": {"code": next_business_code("quality.item-library")},
        })

    @extend_schema(summary="启用或停用检验项目", responses=None)
    @action(detail=True, methods=["post"], url_path="toggle-status")
    def toggle_status(self, request, pk=None):
        obj = self.get_object()
        obj.status = "DISABLED" if obj.status == "ENABLED" else "ENABLED"
        obj.save(update_fields=["status", "updated_at"])
        label = obj.get_status_display()
        return Response({
            "code": 0,
            "msg": "已%s" % label,
            "data": {"status": obj.status, "status_label": label},
        })

    @extend_schema(summary="取数据类型、分类、工具、单位等下拉选项", responses=None)
    @action(detail=False, methods=["get"], url_path="options")
    def options(self, request):
        """把枚举放在后端，前端不再各写一份，避免两边不一致。

        category / tool / unit 是「建议值」而不是枚举：用户可以在表单里直接输入新值，
        因此这里只给常用列表，库里出现过的历史值也一并带上，方便选择。
        """
        used_categories = list(
            QcItemLibrary.objects.exclude(category="")
            .values_list("category", flat=True)
            .distinct()
        )
        used_tools = list(
            QcItemLibrary.objects.exclude(tool="")
            .values_list("tool", flat=True)
            .distinct()
        )
        used_units = list(
            QcItemLibrary.objects.exclude(unit="")
            .values_list("unit", flat=True)
            .distinct()
        )

        def merge(defaults, used):
            """建议值在前，库里已用过的值补充在后，去重并保持顺序。"""
            out = list(defaults)
            for v in sorted(used):
                if v not in out:
                    out.append(v)
            return out

        return Response({
            "code": 0,
            "msg": "",
            "data": {
                "value_types": [
                    {"value": k, "label": v} for k, v in VALUE_TYPE_CHOICES
                ],
                "statuses": [{"value": k, "label": v} for k, v in STATUS_CHOICES],
                "categories": merge(CATEGORY_OPTIONS, used_categories),
                "tools": merge(TOOL_OPTIONS, used_tools),
                "units": merge(UNIT_OPTIONS, used_units),
            },
        })