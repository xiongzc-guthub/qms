"""缺陷原因库的接口。

路由由 apps/qc_defect/urls.py 注册，主控把该 urls.py 挂到 /api/v1/qc/defect/ 下，
最终地址形如：
    GET    /api/v1/qc/defect/categories/
    GET    /api/v1/qc/defect/categories/tree/
    GET    /api/v1/qc/defect/reasons/
    GET    /api/v1/qc/defect/reasons/next-code/
    POST   /api/v1/qc/defect/reasons/{id}/toggle-status/
    GET    /api/v1/qc/defect/reasons/options/
"""
from django.db.models import Count, Q
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .constants import CATEGORY_SUGGESTIONS, DEPT_SUGGESTIONS, SEVERITY_CHOICES
from apps.business_codes.service import next_code as next_business_code

from .models import DefectCategory, DefectReason
from .serializers import (
    DefectCategorySerializer,
    DefectReasonDetailSerializer,
    DefectReasonListSerializer,
)


class DefectCategoryViewSet(viewsets.ModelViewSet):
    """缺陷分类。树形结构，分类条数有限，不分页，一次返回全部。"""

    queryset = DefectCategory.objects.all()
    serializer_class = DefectCategorySerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ["is_active", "parent", "level"]
    search_fields = ["name", "code", "path_name"]
    ordering_fields = ["sort", "id", "name"]
    pagination_class = None

    def get_queryset(self):
        return DefectCategory.objects.select_related("parent").annotate(
            reason_count=Count("reasons", distinct=True)
        )

    def destroy(self, request, *args, **kwargs):
        """删除前给出明确原因。

        分类被下级分类或缺陷原因引用时数据库会抛 ProtectedError，
        默认会变成 500，前端只能看到「服务异常」。这里转成 400 + 中文提示，
        告诉用户该改成停用或先移走下级。
        """
        from django.db.models import ProtectedError

        obj = self.get_object()
        try:
            obj.delete()
        except ProtectedError:
            return Response(
                {"code": 1, "msg": "该分类下还有下级分类或缺陷原因，无法删除，请改为停用或先移走下级"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(summary="获取缺陷分类树", responses=None)
    @action(detail=False, methods=["get"], url_path="tree")
    def tree(self, request):
        """返回已经组装好的树，前端直接渲染。

        默认只返回启用的分类；带 ?all=1 时连停用的一起返回（分类管理弹窗用）。
        """
        qs = self.get_queryset()
        want_all = request.query_params.get("all") in ("1", "true", "True")
        if not want_all:
            qs = qs.filter(is_active=True)
        nodes = list(qs)
        by_id = {}
        for n in nodes:
            by_id[n.id] = {
                "id": n.id,
                "name": n.name,
                "code": n.code,
                "parent": n.parent_id,
                "path_name": n.path_name,
                "level": n.level,
                "sort": n.sort,
                "is_active": n.is_active,
                "remark": n.remark,
                "reason_count": n.reason_count,
                "children": [],
            }
        roots = []
        for n in nodes:
            item = by_id[n.id]
            # 上级被停用或不在结果集里时，该节点升为根，避免整枝消失
            if n.parent_id and n.parent_id in by_id:
                by_id[n.parent_id]["children"].append(item)
            else:
                roots.append(item)
        return Response({"code": 0, "msg": "", "data": roots})


class DefectReasonViewSet(viewsets.ModelViewSet):
    """缺陷原因库。支持分页、搜索、按分类/严重程度/状态过滤。"""

    permission_classes = [IsAuthenticated]
    filterset_fields = ["category", "severity", "is_active"]
    search_fields = ["code", "name", "description", "cause_analysis", "responsible_dept"]
    ordering_fields = ["id", "code", "name", "severity", "created_at", "updated_at"]
    ordering = ["-id"]

    def get_queryset(self):
        qs = DefectReason.objects.select_related("category", "created_by")
        # 支持按分类过滤时连带下级分类，避免点了父分类查不到子分类下的缺陷
        category = self.request.query_params.get("category_tree")
        if category:
            try:
                node = DefectCategory.objects.get(pk=category)
            except DefectCategory.DoesNotExist:
                return qs.none()
            ids = [node.id]
            frontier = [node]
            depth = 0
            while frontier and depth < 20:
                children = list(DefectCategory.objects.filter(parent__in=frontier))
                ids.extend([c.id for c in children])
                frontier = children
                depth += 1
            qs = qs.filter(category_id__in=ids)
        return qs

    def get_serializer_class(self):
        if self.action == "list":
            return DefectReasonListSerializer
        return DefectReasonDetailSerializer

    @extend_schema(summary="获取下一个可用缺陷编码", responses=None)
    @action(detail=False, methods=["get"], url_path="next-code")
    def next_code(self, request):
        """前端新增时自动填入，用户仍可修改。"""
        return Response({
            "code": 0,
            "msg": "",
            "data": {"code": next_business_code("quality.defect-reasons")},
        })

    @extend_schema(summary="取严重程度、常用分类与责任部门下拉选项", responses=None)
    @action(detail=False, methods=["get"], url_path="options")
    def options(self, request):
        """把枚举放在后端，前端不再各写一份，避免两边不一致。"""
        return Response({
            "code": 0,
            "msg": "",
            "data": {
                "severities": [
                    {"value": k, "label": v} for k, v in SEVERITY_CHOICES
                ],
                "categories": CATEGORY_SUGGESTIONS,
                "depts": DEPT_SUGGESTIONS,
            },
        })

    @extend_schema(summary="启用或停用缺陷原因", responses=None)
    @action(detail=True, methods=["post"], url_path="toggle-status")
    def toggle_status(self, request, pk=None):
        obj = self.get_object()
        obj.is_active = not obj.is_active
        obj.save(update_fields=["is_active", "updated_at"])
        return Response({
            "code": 0,
            "msg": "",
            "data": {"is_active": obj.is_active},
        })

    def destroy(self, request, *args, **kwargs):
        """删除前给出明确原因，避免前端只看到英文 ProtectedError 报错。"""
        from django.db.models import ProtectedError

        obj = self.get_object()
        try:
            obj.delete()
        except ProtectedError:
            return Response(
                {"code": 1, "msg": "该缺陷原因已被检验单或报废单引用，无法删除，请改为停用"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)