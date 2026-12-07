from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.db.models.deletion import ProtectedError
from django_filters import rest_framework as filters
from rest_framework import serializers, status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import PqcCategorySetting, PqcControlPlan, PqcInspectionContent
from .serializers import PqcCategorySettingSerializer, PqcControlPlanSerializer, PqcInspectionContentSerializer


class PqcFilter(filters.FilterSet):
    material = filters.CharFilter(method="filter_material", label="产品物料 ID 或 null（通用）")
    material_isnull = filters.BooleanFilter(method="filter_material_isnull", label="是否为通用范围")
    is_effective = filters.BooleanFilter(method="filter_effective", label="结合上游状态判断是否有效")
    material_lookup = "material"

    @staticmethod
    def active_scope(prefix=""):
        return Q(**{
            f"{prefix}is_active": True,
            f"{prefix}process_step__is_active": True,
            f"{prefix}inspection_category__is_active": True,
        }) & (
            Q(**{f"{prefix}material__isnull": True}) | Q(**{f"{prefix}material__status": "ENABLED"})
        )

    def effective_condition(self):
        return self.active_scope()

    def filter_effective(self, queryset, name, value):
        condition = self.effective_condition()
        return queryset.filter(condition) if value else queryset.exclude(condition)

    def filter_material(self, queryset, name, value):
        if value.lower() == "null":
            return queryset.filter(**{f"{self.material_lookup}__isnull": True})
        if not (value.isascii() and value.isdecimal() and len(value) <= 19 and 0 < int(value) <= 2**63 - 1):
            raise serializers.ValidationError({"material": "请输入有效的物料 ID，或使用 null 筛选通用记录。"})
        return queryset.filter(**{f"{self.material_lookup}_id": int(value)})

    def filter_material_isnull(self, queryset, name, value):
        return queryset.filter(**{f"{self.material_lookup}__isnull": value})


class InspectionContentFilter(PqcFilter):
    def effective_condition(self):
        return self.active_scope() & Q(check_method__is_active=True)

    class Meta:
        model = PqcInspectionContent
        fields = ["is_active", "process_step", "inspection_category", "item_library", "check_method"]


class CategorySettingFilter(PqcFilter):
    class Meta:
        model = PqcCategorySetting
        fields = ["is_active", "process_step", "inspection_category"]


class ControlPlanFilter(PqcFilter):
    material_lookup = "category_setting__material"

    def effective_condition(self):
        same_range = Q(
            category_setting__process_step_id=F("content__process_step_id"),
            category_setting__inspection_category_id=F("content__inspection_category_id"),
        ) & (
            Q(
                category_setting__material_id=F("content__material_id"),
                category_setting__material__isnull=False, content__material__isnull=False,
            )
            | Q(category_setting__material__isnull=True, content__material__isnull=True)
        )
        return self.active_scope("category_setting__") & self.active_scope("content__") & same_range & Q(
            is_active=True, content__check_method__is_active=True,
        )

    class Meta:
        model = PqcControlPlan
        fields = ["is_active", "category_setting", "content", "frequency_type"]


class PqcViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action in ("update", "partial_update", "destroy"):
            # 只锁主行，避免 PostgreSQL 对可空物料的外连接报错。
            queryset = queryset.select_for_update(of=("self",))
        return queryset

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "lock_scope": self.action in ("create", "update", "partial_update")}

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        response.data = {"code": 0, "msg": "", "data": response.data}
        return response

    def create(self, request, *args, **kwargs):
        return self._write(super().create, request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        return self._write(super().update, request, *args, **kwargs)

    def _write(self, action, request, *args, **kwargs):
        try:
            with transaction.atomic():
                response = action(request, *args, **kwargs)
        except IntegrityError as exc:
            # 并发提交以约束为准，仅转换本模块已知的重复记录错误。
            diag = getattr(exc.__cause__, "diag", None)
            constraint = getattr(diag, "constraint_name", "") or ""
            if constraint.startswith(("pqc_content_unique_", "pqc_category_unique_", "pqc_control_unique_")):
                return Response({"code": 409, "msg": "同范围的配置已存在，请刷新后检查。"}, status=409)
            raise
        response.data = {"code": 0, "msg": "已保存", "data": response.data}
        return response

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        try:
            super().destroy(request, *args, **kwargs)
        except ProtectedError:
            return Response(
                {"code": 409, "msg": "该配置已被引用，不能删除，请改为停用。"},
                status=status.HTTP_409_CONFLICT,
            )
        return Response({"code": 0, "msg": "已删除", "data": None})


SCOPE_SEARCH = (
    "material__code", "material__name", "process_step__code", "process_step__name",
    "inspection_category__code", "inspection_category__name",
)
BASE_ORDERING = ("id", "code", "created_at", "updated_at")


class PqcInspectionContentViewSet(PqcViewSet):
    queryset = PqcInspectionContent.objects.select_related(
        "material", "process_step", "inspection_category", "check_method",
    )
    serializer_class = PqcInspectionContentSerializer
    filterset_class = InspectionContentFilter
    search_fields = ("code", *SCOPE_SEARCH, "legacy_item_code", "item_name", "tool", "check_method__name", "standard", "remark")
    ordering_fields = (*BASE_ORDERING, "sort_order")


class PqcCategorySettingViewSet(PqcViewSet):
    queryset = PqcCategorySetting.objects.select_related("material", "process_step", "inspection_category")
    serializer_class = PqcCategorySettingSerializer
    filterset_class = CategorySettingFilter
    search_fields = ("code", *SCOPE_SEARCH, "remark")
    ordering_fields = BASE_ORDERING


class PqcControlPlanViewSet(PqcViewSet):
    queryset = PqcControlPlan.objects.select_related(
        "category_setting__material", "category_setting__process_step", "category_setting__inspection_category",
        "content__material", "content__process_step", "content__inspection_category",
        "content__check_method",
    )
    serializer_class = PqcControlPlanSerializer
    filterset_class = ControlPlanFilter
    search_fields = (
        "code", *(f"category_setting__{field}" for field in SCOPE_SEARCH),
        "content__code", "content__legacy_item_code", "content__item_name", "content__check_method__name", "remark",
    )
    ordering_fields = (*BASE_ORDERING, "frequency_type", "sample_size")
