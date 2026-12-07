from django.db import IntegrityError, transaction
from django.db.models import Count, Prefetch
from django.db.models.deletion import ProtectedError
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .category_serializers import PlanCategoryMaintenanceSerializer
from .constants import TRIGGER_LABELS, default_trigger_config
from .models import PlanCategory, QcItem, QcPlan
from .serializers import QcPlanDetailSerializer, QcPlanListSerializer


class PlanCategoryViewSet(viewsets.ModelViewSet):
    """方案分类增删改查。"""

    queryset = PlanCategory.objects.annotate(plan_count=Count("plans"))
    serializer_class = PlanCategoryMaintenanceSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ["is_active"]
    search_fields = ["name", "code"]
    ordering_fields = ["sort", "id"]
    ordering = ["sort", "id"]

    def destroy(self, request, *args, **kwargs):
        category = self.get_object()
        category_id = category.pk
        # PROTECT 保留所有既有方案的分类引用；并发建方案时外键再次兜底。
        try:
            with transaction.atomic():
                self.perform_destroy(category)
        except ProtectedError:
            pass
        except IntegrityError:
            if not QcPlan.objects.filter(category_id=category_id).exists():
                raise
        else:
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(
            {"code": 1, "msg": "该分类已被质检方案使用，不能删除，可改为停用。"},
            status=status.HTTP_409_CONFLICT,
        )


class QcPlanViewSet(viewsets.ModelViewSet):
    """质检方案。

    列表返回精简字段，详情返回含检验方式与检验项目的完整结构。
    保存时 methods 与 items 采用整体覆盖策略。
    """

    permission_classes = [IsAuthenticated]
    filterset_fields = ["status", "category", "need_serial"]
    search_fields = ["plan_no", "name", "remark"]
    ordering_fields = ["id", "created_at", "updated_at"]

    def get_queryset(self):
        return (
            QcPlan.objects.select_related("category", "created_by")
            .prefetch_related(
                "methods", Prefetch("items", queryset=QcItem.objects.select_related("item_library")),
            )
            .annotate(item_count=Count("items", distinct=True))
        )

    def get_serializer_class(self):
        if self.action == "list":
            return QcPlanListSerializer
        return QcPlanDetailSerializer

    @extend_schema(summary="获取触发条件默认值与含义", responses=None)
    @action(detail=False, methods=["get"], url_path="trigger-template")
    def trigger_template(self, request):
        """前端新建方案时取默认触发条件，避免前后端各写一份。"""
        return Response({
            "code": 0,
            "msg": "",
            "data": {
                "config": default_trigger_config(),
                "labels": TRIGGER_LABELS,
            },
        })

    @extend_schema(summary="启用或停用方案", responses=None)
    @action(detail=True, methods=["post"], url_path="toggle-status")
    def toggle_status(self, request, pk=None):
        plan = self.get_object()
        if plan.status == "ENABLED":
            plan.status = "DISABLED"
        else:
            # 没有检验方式或检验项目的方案不允许启用，避免产生空方案
            if not plan.methods.exists():
                return Response(
                    {"code": 1, "msg": "方案没有任何检验方式，不能启用"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            plan.status = "ENABLED"
        plan.save(update_fields=["status", "updated_at"])
        return Response({"code": 0, "msg": "", "data": {"status": plan.status}})

    @extend_schema(summary="上传检验指导书", responses=None)
    @action(detail=False, methods=["post"], url_path="upload-guide")
    def upload_guide(self, request):
        """上传检验指导书，返回相对路径。

        前端拿到 file 字段后再随方案一起保存，避免方案未保存就产生游离文件登记。
        """
        from django.core.files.storage import default_storage

        f = request.FILES.get("file")
        if not f:
            return Response(
                {"code": 1, "msg": "没有收到文件"}, status=status.HTTP_400_BAD_REQUEST
            )
        # 只允许常见文档与图片，防止上传可执行文件
        allowed = {".pdf", ".doc", ".docx", ".jpg", ".jpeg", ".png"}
        import os

        ext = os.path.splitext(f.name)[1].lower()
        if ext not in allowed:
            return Response(
                {"code": 1, "msg": "只允许上传 PDF、Word、图片"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        # 限制 20MB，避免误传大文件占满磁盘
        if f.size > 20 * 1024 * 1024:
            return Response(
                {"code": 1, "msg": "文件不能超过 20MB"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        path = default_storage.save("qc_guide/%s" % f.name, f)
        return Response({
            "code": 0,
            "msg": "",
            "data": {"file": path, "name": f.name, "url": default_storage.url(path)},
        })
