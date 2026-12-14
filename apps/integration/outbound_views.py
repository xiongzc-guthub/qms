"""系统集成：出站配置仅保存，双向监控只读。"""
from django.db import models, transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status, viewsets
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.core.pagination import StandardPagination

from .models import InboundLog, OutboundConfig, OutboundReceipt, OutboundStatus
from .outbound_serializers import MonitorQuery, MonitorRowSerializer, OutboundConfigSerializer, outbound_options


INTEGRATION_MENU_CODE = 'sys.integration'
INTEGRATION_CONFIG_MENU_CODE = 'sys.integration.config'
INTEGRATION_DEBUG_MENU_CODE = 'sys.integration.debug'
INTEGRATION_MONITOR_MENU_CODE = 'sys.integration.monitor'

# 接口管理分组重构后，「接口配置」「接口调试」「接口监控」都是独立权限点。
# 仍接受旧的父级编码，重构前已授权的角色无需重新分配即可继续访问。
INTEGRATION_MENU_CODES = (
    INTEGRATION_CONFIG_MENU_CODE,
    INTEGRATION_DEBUG_MENU_CODE,
    INTEGRATION_MONITOR_MENU_CODE,
    INTEGRATION_MENU_CODE,
)


class HasIntegrationMenu(BasePermission):
    message = '没有接口管理的访问权限。'

    def has_permission(self, request, view):
        user = request.user
        if not user.is_authenticated or user.pk is None or not user.account_is_available() or user.must_change_password:
            return False
        return user.is_superuser or user.effective_roles().filter(
            menus__code__in=INTEGRATION_MENU_CODES, menus__menu_type='MENU',
        ).exists()


def _success(data, *, status_code=status.HTTP_200_OK):
    return Response({'code': 0, 'msg': '', 'data': data}, status=status_code)


class OutboundConfigViewSet(viewsets.GenericViewSet):
    queryset = OutboundConfig.objects.all()
    serializer_class = OutboundConfigSerializer
    permission_classes = [HasIntegrationMenu]
    filter_backends = []
    pagination_class = StandardPagination

    def list(self, request):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    def create(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return _success(serializer.data, status_code=status.HTTP_201_CREATED)

    @transaction.atomic
    def partial_update(self, request, pk):
        if pk < 1 or pk > 2**63 - 1:
            from rest_framework.exceptions import NotFound
            raise NotFound('出站配置不存在。')
        config = get_object_or_404(self.get_queryset().select_for_update(), pk=pk)
        serializer = self.get_serializer(config, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return _success(serializer.data)


class OutboundOptionsView(generics.GenericAPIView):
    permission_classes = [HasIntegrationMenu]

    @extend_schema(responses={200: dict})
    def get(self, request):
        return _success(outbound_options())


class MonitorView(generics.ListAPIView):
    """已废弃：旧版双向日志总表，保留给既有客户端，新页面改用接口清单与执行明细。"""

    permission_classes = [HasIntegrationMenu]
    serializer_class = MonitorRowSerializer
    pagination_class = StandardPagination
    filter_backends = []

    @extend_schema(
        parameters=[MonitorQuery],
        deprecated=True,
        description='已废弃：请改用 GET /api/v1/integration/interfaces/ 与 '
                    'GET /api/v1/integration/interfaces/<key>/executions/。',
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        qs = MonitorQuery(data=self.request.query_params)
        qs.is_valid(raise_exception=True)
        direction, status_filter, search = (qs.validated_data.get(key) for key in ('direction', 'status', 'search'))
        # 只投影安全列；禁用各模型默认排序，在数据库中合并、全局排序与分页。
        columns = ('id', 'direction', 'event_type', 'source_no', 'system', 'status', 'target_url',
                   'created_at', 'payload', 'receipt', 'error')
        inbound = outbound = None
        if direction != 'OUTBOUND' and status_filter not in OutboundStatus.values:
            inbound = InboundLog.objects.order_by().annotate(
                direction=models.Value('INBOUND'), event_type=models.F('inspection_type'),
                system=models.Case(
                    models.When(inspection_type='IQC_PURCHASE_ARRIVAL', then=models.Value('mes')),
                    default=models.Value('INBOUND'), output_field=models.CharField(),
                ),
                status=models.Case(models.When(result_code=0, then=models.Value('RECEIVED')),
                                   default=models.Value('FAILED'), output_field=models.CharField()),
                target_url=models.Value(None, output_field=models.CharField()),
                payload=models.Value(None, output_field=models.JSONField()),
                receipt=models.Value(None, output_field=models.JSONField()),
                error=models.Case(
                    models.When(result_code=0, then=models.Value('')),
                    default=models.Func(
                        models.F('raw_payload'), models.Value('error_detail'),
                        function='jsonb_extract_path_text', output_field=models.CharField(),
                    ),
                    output_field=models.CharField(),
                ),
            )
            if status_filter:
                inbound = inbound.filter(status=status_filter)
            if search:
                inbound = inbound.filter(models.Q(source_no__icontains=search) | models.Q(inspection_type__icontains=search)
                                         | models.Q(system__icontains=search))
            inbound = inbound.values(*columns)
        if direction != 'INBOUND' and status_filter not in ('RECEIVED', 'FAILED'):
            outbound = OutboundReceipt.objects.order_by().annotate(
                direction=models.Value('OUTBOUND'), event_type=models.F('event__event_type'),
                source_no=models.F('event__source_no'), system=models.F('target_system'),
            )
            if status_filter:
                outbound = outbound.filter(status=status_filter)
            if search:
                outbound = outbound.filter(models.Q(source_no__icontains=search) | models.Q(event_type__icontains=search)
                                           | models.Q(system__icontains=search))
            outbound = outbound.values(*columns)
        if inbound is not None and outbound is not None:
            queryset = inbound.union(outbound, all=True)
        elif inbound is not None:
            queryset = inbound
        elif outbound is not None:
            queryset = outbound
        else:
            return OutboundReceipt.objects.none()
        return queryset.order_by('-created_at', 'direction', '-id')
