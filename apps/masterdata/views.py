from django.db.models import Count, Q
from django.db.models.deletion import ProtectedError
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.response import Response

from .constants import MATERIAL_TYPE_CHOICES, UNIT_OPTIONS
from apps.business_codes.service import next_code as next_business_code

from .directory import HasDirectoryMenu
from .models import Material, MaterialCategory
from .serializers import (
    MaterialCategorySerializer,
    MaterialDetailSerializer,
    MaterialListSerializer,
)


class MaterialCategoryViewSet(viewsets.ModelViewSet):
    """物料分类。树形结构，前端按 parent 自行组装成树。"""

    queryset = MaterialCategory.objects.all()
    serializer_class = MaterialCategorySerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ["is_active", "parent", "level"]
    search_fields = ["name", "code", "path_name"]
    pagination_class = None  # 分类数量有限，一次返回全部

    def get_queryset(self):
        return MaterialCategory.objects.annotate(
            material_count=Count("materials", distinct=True)
        )

    @extend_schema(summary="获取分类树", responses=None)
    @action(detail=False, methods=["get"], url_path="tree")
    def tree(self, request):
        """返回已经组装好的树，前端直接渲染。"""
        nodes = list(self.get_queryset().filter(is_active=True))
        by_id = {}
        for n in nodes:
            by_id[n.id] = {
                "id": n.id,
                "name": n.name,
                "code": n.code,
                "path_name": n.path_name,
                "level": n.level,
                "material_count": n.material_count,
                "children": [],
            }
        roots = []
        for n in nodes:
            item = by_id[n.id]
            if n.parent_id and n.parent_id in by_id:
                by_id[n.parent_id]["children"].append(item)
            else:
                roots.append(item)
        return Response({"code": 0, "msg": "", "data": roots})


class MaterialViewSet(viewsets.ModelViewSet):
    """物料主数据。"""

    permission_classes = [IsAuthenticated]
    menu_code = 'md_material'

    def get_permissions(self):
        # 保留各检验配置现有的物料查找；完整详情和维护使用定义菜单授权。
        if self.request.method not in SAFE_METHODS or self.action == 'retrieve':
            return [HasDirectoryMenu()]
        return super().get_permissions()

    filterset_fields = ["material_type", "status", "category", "is_free_pass", "is_key_part"]
    search_fields = ["code", "name", "spec", "drawing_no", "brand", "mes_model", "mes_category", "mes_source_type", "mes_color", "mes_size"]
    ordering_fields = ["id", "code", "created_at", "updated_at"]

    def get_queryset(self):
        qs = Material.objects.select_related("category", "default_plan", "created_by")
        # 支持按分类过滤时连带下级分类，避免选了父分类查不到子分类的物料
        category = self.request.query_params.get("category_tree")
        if category:
            try:
                node = MaterialCategory.objects.get(pk=category)
            except MaterialCategory.DoesNotExist:
                return qs.none()
            ids = [node.id]
            frontier = [node]
            depth = 0
            while frontier and depth < 20:
                children = list(MaterialCategory.objects.filter(parent__in=frontier))
                ids.extend([c.id for c in children])
                frontier = children
                depth += 1
            qs = qs.filter(category_id__in=ids)
        return qs

    def get_serializer_class(self):
        if self.action == "list":
            return MaterialListSerializer
        return MaterialDetailSerializer

    def destroy(self, request, *args, **kwargs):
        if self.get_object().mes_source_id:
            return Response({"code": 409, "msg": "该产品来自 MES，不能删除，可改为停用"},
                            status=status.HTTP_409_CONFLICT)
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            return Response({"code": 409, "msg": "该物料已被检验配置引用，不能删除，可改为停用"},
                            status=status.HTTP_409_CONFLICT)

    @extend_schema(
        summary="获取下一个可用物料编码",
        parameters=[OpenApiParameter("material_type", str, description="物料类型代码")],
        responses=None,
    )
    @action(detail=False, methods=["get"], url_path="next-code")
    def next_code(self, request):
        """按类型生成下一个编码。前端新增时自动填入，用户仍可修改。"""
        mtype = request.query_params.get("material_type", "RAW")
        return Response({
            "code": 0,
            "msg": "",
            "data": {"code": next_business_code("masterdata.materials", {"material_type": mtype})},
        })

    @extend_schema(summary="取物料类型与单位等下拉选项", responses=None)
    @action(detail=False, methods=["get"], url_path="options")
    def options(self, request):
        """把枚举放在后端，前端不再各写一份，避免两边不一致。"""
        return Response({
            "code": 0,
            "msg": "",
            "data": {
                "material_types": [
                    {"value": k, "label": v} for k, v in MATERIAL_TYPE_CHOICES
                ],
                "units": UNIT_OPTIONS,
            },
        })

    @extend_schema(summary="启用或停用物料", responses=None)
    @action(detail=True, methods=["post"], url_path="toggle-status")
    def toggle_status(self, request, pk=None):
        obj = self.get_object()
        obj.status = "DISABLED" if obj.status == "ENABLED" else "ENABLED"
        obj.save(update_fields=["status", "updated_at"])
        return Response({"code": 0, "msg": "", "data": {"status": obj.status}})
