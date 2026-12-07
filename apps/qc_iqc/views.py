from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django_filters import rest_framework as filters
from rest_framework import serializers, status, viewsets
from rest_framework.response import Response

from apps.masterdata.models import Material
from apps.qc_config.models import CheckMethod, InspectionCategory

from .models import IqcContent, IqcContentGroup, IqcMaterialAttribute, IqcSamplingRatio
from .serializers import (
    IqcContentGroupSerializer, IqcContentSerializer, IqcMaterialAttributeSerializer, IqcSamplingRatioSerializer,
)


class IqcDefinitionViewSet(viewsets.ModelViewSet):
    ordering_fields = ["id", "code", "created_at", "updated_at"]

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        response.data = {"code": 0, "msg": "", "data": response.data}
        return response

    def create(self, request, *args, **kwargs):
        response = super().create(request, *args, **kwargs)
        response.data = {"code": 0, "msg": "", "data": response.data}
        return response

    def update(self, request, *args, **kwargs):
        response = super().update(request, *args, **kwargs)
        response.data = {"code": 0, "msg": "已保存", "data": response.data}
        return response

    def destroy(self, request, *args, **kwargs):
        try:
            self.perform_destroy(self.get_object())
        except ProtectedError:
            return Response({"code": 409, "msg": "该记录已被引用，不能删除，请改为停用。", "data": None}, status=409)
        return Response({"code": 0, "msg": "已删除", "data": None}, status=status.HTTP_200_OK)

    def perform_create(self, serializer):
        self._save_definition(serializer)

    def perform_update(self, serializer):
        self._save_definition(serializer)

    @staticmethod
    def _save_definition(serializer):
        try:
            with transaction.atomic():
                serializer.save()
        except IntegrityError as exc:
            # 串行校验之后仍可能发生并发保存；只翻译本模块的唯一约束冲突。
            constraint = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", "")
            if constraint and constraint.startswith("uq_iqc_"):
                raise serializers.ValidationError({"non_field_errors": [serializer.duplicate_message]}) from exc
            raise


class NullableMaterialFilter(filters.FilterSet):
    material = filters.ModelChoiceFilter(
        queryset=Material.objects.all(), null_label="通用配置", null_value="null",
        help_text="填写物料 ID；填写 null 仅查询通用配置。",
    )
    material_isnull = filters.BooleanFilter(field_name="material", lookup_expr="isnull")


class IqcContentGroupFilter(NullableMaterialFilter):
    class Meta:
        model = IqcContentGroup
        fields = ["is_active", "is_required", "material", "material_isnull", "category", "check_method"]


class IqcContentGroupViewSet(IqcDefinitionViewSet):
    queryset = IqcContentGroup.objects.select_related("material", "category", "check_method")
    serializer_class = IqcContentGroupSerializer
    filterset_class = IqcContentGroupFilter
    search_fields = ["code", "material__code", "material__name", "category__name", "check_method__name", "remark"]


class IqcContentFilter(filters.FilterSet):
    material = filters.ModelChoiceFilter(
        field_name="group__material", queryset=Material.objects.all(), null_label="通用配置", null_value="null",
    )
    material_isnull = filters.BooleanFilter(field_name="group__material", lookup_expr="isnull")
    category = filters.ModelChoiceFilter(field_name="group__category", queryset=InspectionCategory.objects.all())
    check_method = filters.ModelChoiceFilter(field_name="group__check_method", queryset=CheckMethod.objects.all())

    class Meta:
        model = IqcContent
        fields = ["is_active", "group", "material", "material_isnull", "category", "check_method", "item"]


class IqcContentViewSet(IqcDefinitionViewSet):
    queryset = IqcContent.objects.select_related("group__material", "group__category", "group__check_method")
    serializer_class = IqcContentSerializer
    filterset_class = IqcContentFilter
    search_fields = [
        "code", "group__material__code", "group__material__name", "group__category__name", "group__check_method__name",
        "item_code", "item_name", "tool", "standard", "inspection_requirement",
    ]


class IqcSamplingRatioFilter(filters.FilterSet):
    material = filters.ModelChoiceFilter(
        queryset=Material.objects.all(), null_label="通用规则", null_value="null",
        help_text="填写物料 ID；填写 null 仅查询通用规则。",
    )

    material_isnull = filters.BooleanFilter(field_name="material", lookup_expr="isnull")

    class Meta:
        model = IqcSamplingRatio
        fields = ["is_active", "material", "material_isnull", "category"]


class IqcSamplingRatioViewSet(IqcDefinitionViewSet):
    queryset = IqcSamplingRatio.objects.select_related("material", "category")
    serializer_class = IqcSamplingRatioSerializer
    filterset_class = IqcSamplingRatioFilter
    search_fields = ["code", "material__code", "material__name", "category__name", "aql_mark"]


class IqcMaterialAttributeViewSet(IqcDefinitionViewSet):
    queryset = IqcMaterialAttribute.objects.select_related("material")
    serializer_class = IqcMaterialAttributeSerializer
    filterset_fields = ["is_active", "material"]
    search_fields = ["code", "material__code", "material__name", "name", "remark"]
