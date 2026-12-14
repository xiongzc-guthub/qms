"""报废确认列表和显式动作；所有读取、扫码与写入检查相同菜单授权。"""
from django.db import transaction
from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.core.pagination import StandardPagination

from .models import ScrapAction, ScrapConfirmation
from .serializers import (
    ScrapConfirmationDetailSerializer, ScrapConfirmationSerializer, ScrapConfirmInput, ScrapListQuery, ScrapReasonInput,
)
from .services import ScrapTransitionError, transition_scrap


SCRAP_CONFIRMATION_MENU_CODE = "qc_scrap.1"


class HasScrapConfirmationMenu(BasePermission):
    message = "没有报废确认的访问权限。"

    def has_permission(self, request, view):
        user = request.user
        if not user.is_authenticated or user.pk is None or not user.account_is_available() or user.must_change_password:
            return False
        return user.is_superuser or user.effective_roles().filter(
            menus__code=SCRAP_CONFIRMATION_MENU_CODE, menus__menu_type="MENU",
        ).exists()


def _success(data):
    return Response({"code": 0, "msg": "", "data": data})


class ScrapConfirmationViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ScrapConfirmationSerializer
    permission_classes = [HasScrapConfirmationMenu]
    pagination_class = StandardPagination
    filter_backends = []
    lookup_value_regex = r"[0-9]{1,19}"

    def get_serializer_class(self):
        if self.action == "retrieve":
            return ScrapConfirmationDetailSerializer
        return super().get_serializer_class()

    def get_queryset(self):
        queryset = ScrapConfirmation.objects.select_related("simulation_receipt")
        if self.action == "retrieve":
            return queryset.prefetch_related("audit_history")
        if self.action != "list":
            return queryset
        serializer = ScrapListQuery(data=self.request.query_params)
        serializer.is_valid(raise_exception=True)
        query = serializer.validated_data
        if "status" in query:
            queryset = queryset.filter(status=query["status"])
        if "task_card" in query:
            queryset = queryset.filter(task_card_no=query["task_card"])
        if keyword := query.get("search"):
            queryset = queryset.filter(
                Q(scrap_no__icontains=keyword) | Q(task_card_no__icontains=keyword) |
                Q(work_order_no__icontains=keyword) | Q(product_code__icontains=keyword) |
                Q(product_name__icontains=keyword) | Q(product_spec__icontains=keyword) |
                Q(drawing_no__icontains=keyword) | Q(process_name__icontains=keyword) |
                Q(scrap_type__icontains=keyword) | Q(applicant__icontains=keyword) |
                Q(declared_reason__icontains=keyword)
            )
        return queryset

    @extend_schema(parameters=[ScrapListQuery])
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        if int(kwargs["pk"]) > 2**63 - 1:
            raise NotFound("报废确认工作单不存在。")
        return _success(self.get_serializer(self.get_object()).data)

    @transaction.atomic
    def _transition(self, request, pk, *, operation, serializer_class):
        # 生成回包前保持行锁，避免下一步操作改变本次回包中的审计或回执。
        serializer = serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        if int(pk) > 2**63 - 1:
            return Response({"detail": "报废确认工作单不存在。", "reason_code": "NOT_FOUND"}, status=404)
        try:
            order = transition_scrap(pk=pk, action=operation, actor=request.user, **serializer.validated_data)
        except ScrapTransitionError as exc:
            data = {"detail": str(exc), "reason_code": exc.code}
            if exc.field:
                data[exc.field] = [str(exc)]
            return Response(data, status=exc.status_code)
        return _success(ScrapConfirmationDetailSerializer(order, context=self.get_serializer_context()).data)

    @extend_schema(request=ScrapConfirmInput, responses=ScrapConfirmationDetailSerializer)
    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        return self._transition(request, pk, operation=ScrapAction.CONFIRM, serializer_class=ScrapConfirmInput)

    @extend_schema(request=ScrapReasonInput, responses=ScrapConfirmationDetailSerializer)
    @action(detail=True, methods=["post"])
    def transfer(self, request, pk=None):
        return self._transition(request, pk, operation=ScrapAction.TRANSFER, serializer_class=ScrapReasonInput)

    @extend_schema(request=ScrapReasonInput, responses=ScrapConfirmationDetailSerializer)
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._transition(request, pk, operation=ScrapAction.REJECT, serializer_class=ScrapReasonInput)
