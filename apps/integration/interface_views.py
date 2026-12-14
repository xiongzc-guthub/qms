"""接口管理 -> 接口监控：接口清单与每个接口的执行明细（只读）。"""
import logging

from django.db import DatabaseError
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.response import Response

from apps.core.pagination import StandardPagination

from . import interface_monitor as monitor
from .interface_serializers import (
    ExecutionQuery,
    ExecutionRowSerializer,
    InterfaceListResponse,
    InterfaceQuery,
    InterfaceRowSerializer,
)
from .outbound_views import HasIntegrationMenu

logger = logging.getLogger(__name__)


def _no_interface():
    return Response({'code': 'invalid_interface', 'msg': '找不到指定的接口。', 'data': None},
                    status=status.HTTP_404_NOT_FOUND)


class _MonitorView(generics.GenericAPIView):
    """共用分页与只读约束；清单在内存中合并配置与统计，明细直接分页留痕表。"""

    permission_classes = [HasIntegrationMenu]
    pagination_class = StandardPagination
    filter_backends = []

    def handle_exception(self, exc):
        if isinstance(exc, DatabaseError):
            logger.error('Integration monitor storage unavailable (%s).', type(exc).__name__)
            return Response({'code': 'storage_unavailable', 'msg': '暂时无法读取接口监控数据，请稍后重试。',
                             'data': None}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return super().handle_exception(exc)


class InterfaceListView(_MonitorView):
    """一行一个接口：开关来自接口配置，统计来自入站留痕与出站回执。"""

    serializer_class = InterfaceRowSerializer

    @extend_schema(
        parameters=[InterfaceQuery],
        responses={200: InterfaceListResponse},
        description='接口配置清单（含监控统计）。监控数据来源于启用的接口配置，'
                    '每一行代表一个接口，行末「执行明细」调用 executions 接口。',
    )
    def get(self, request):
        query = InterfaceQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        direction = query.validated_data.get('direction')
        wanted_status = query.validated_data.get('status')
        search = query.validated_data.get('search', '')

        rows = monitor.ordered_rows([monitor.summarize(definition) for definition in monitor.interface_definitions()])
        if direction:
            rows = [row for row in rows if row['direction'] == direction]
        if wanted_status:
            rows = [row for row in rows if row['last_status'] == wanted_status]
        if search:
            rows = [row for row in rows if monitor.matches_search(row, search)]
        page = self.paginate_queryset(InterfaceRowSerializer(rows, many=True).data)
        return self.get_paginated_response(page)


class InterfaceExecutionView(_MonitorView):
    """某个接口的执行明细：成功或失败、安全原因，以及该次执行的业务字段。"""

    serializer_class = ExecutionRowSerializer

    @extend_schema(
        parameters=[
            ExecutionQuery,
            OpenApiParameter('key', str, OpenApiParameter.PATH,
                             description='接口键，如 unified-auth、masterdata-product、purchase-arrivals、outbound-1-mes。'),
        ],
        responses={200: InterfaceListResponse},
        description='按接口键分页查看执行明细。不返回任何口令、令牌或报文原文。',
    )
    def get(self, request, key):
        # 键只用于挑选已定义的接口，不会拼进任何查询；未知键统一 404。
        definition = monitor.find_definition(key) if monitor.is_valid_key(key) else None
        if definition is None:
            return _no_interface()
        query = ExecutionQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        rows = monitor.execution_queryset(definition, query.validated_data.get('status'))
        page = self.paginate_queryset(rows)
        data = [monitor.execution_row(definition, row) for row in page]
        return self.get_paginated_response(ExecutionRowSerializer(data, many=True).data)