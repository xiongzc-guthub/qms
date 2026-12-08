from django.db.models.deletion import ProtectedError
from rest_framework import status, viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.menu_permissions import RequiresConfigWriteMenu
from rest_framework.response import Response

from .category_ownership import annotate_category_references, legacy_iqc_category_filter
from .models import CheckMethod, InspectionCategory, ProcessScrapRule, ProcessStep, ScrapAttribute, ScrapType
from .serializers import (
    CheckMethodSerializer,
    InspectionCategorySerializer,
    ProcessScrapRuleSerializer,
    ProcessStepSerializer,
    ScrapAttributeSerializer,
    ScrapTypeSerializer,
)


class ConfigViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, RequiresConfigWriteMenu]
    filterset_fields = ["is_active"]
    ordering_fields = ["id", "code", "created_at", "updated_at"]

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            self.perform_destroy(instance)
        except ProtectedError:
            label = instance._meta.verbose_name
            return Response(
                {"code": 409, "msg": f"该{label}已被引用，不能删除，请改为停用。"},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class NamedConfigViewSet(ConfigViewSet):
    search_fields = ["code", "name", "remark"]
    ordering_fields = ConfigViewSet.ordering_fields + ["name"]


class InspectionCategoryViewSet(NamedConfigViewSet):
    write_menu_code = 'qc_definitions.categories'
    queryset = InspectionCategory.objects.all()
    serializer_class = InspectionCategorySerializer
    filterset_fields = NamedConfigViewSet.filterset_fields + ["work_type"]

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action == "list":
            scope = self.request.query_params.get("scope")
            if scope == "iqc":
                queryset = queryset.filter(legacy_iqc_category_filter())
            elif scope == "pqc":
                queryset = queryset.exclude(work_type__in=("", InspectionCategory.WorkType.INCOMING))
        if self.action in ("list", "retrieve"):
            queryset = annotate_category_references(queryset)
        return queryset


class CheckMethodViewSet(NamedConfigViewSet):
    write_menu_code = 'qc_definitions.check-methods'
    queryset = CheckMethod.objects.all()
    serializer_class = CheckMethodSerializer


class ScrapAttributeViewSet(NamedConfigViewSet):
    queryset = ScrapAttribute.objects.all()
    serializer_class = ScrapAttributeSerializer


class ScrapTypeViewSet(NamedConfigViewSet):
    queryset = ScrapType.objects.select_related("scrap_attribute")
    serializer_class = ScrapTypeSerializer
    filterset_fields = ["is_active", "scrap_attribute"]
    search_fields = NamedConfigViewSet.search_fields + ["scrap_attribute__name"]


class ProcessStepViewSet(NamedConfigViewSet):
    write_menu_code = 'qc_definitions.processes'
    queryset = ProcessStep.objects.all()
    serializer_class = ProcessStepSerializer


class ProcessScrapRuleViewSet(ConfigViewSet):
    queryset = ProcessScrapRule.objects.select_related("process", "scrap_type__scrap_attribute")
    serializer_class = ProcessScrapRuleSerializer
    filterset_fields = ["is_active", "process", "scrap_type"]
    search_fields = [
        "code", "process__name", "process__code", "scrap_type__name", "scrap_type__code",
        "scrap_type__scrap_attribute__name", "remark",
    ]
