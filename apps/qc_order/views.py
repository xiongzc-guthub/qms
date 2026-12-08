"""过程检与末件检的独立取样和检验作业接口。"""
from rest_framework import filters, mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from .execution_api import ProcessPreviewInput, ProcessRecordInput, ProcessTakeInput
from .execution_models import ProcessExecutionOrder
from .execution_services import (
    ProcessExecutionError, complete_process_execution, create_process_execution,
    preview_process_execution, record_process_sample,
)
from .process_standards import ProcessStandardScope, inspection_categories

from apps.core.pagination import StandardPagination
from apps.qc_config.models import InspectionCategory

from .models import ProcessSamplingItem


def _success(data, status=200):
    return Response({"code": 0, "msg": "", "data": data}, status=status)


def _invoke(service, **kwargs):
    try:
        return service(**kwargs)
    except ProcessExecutionError as exc:
        raise ValidationError({"detail": str(exc), "reason_code": exc.code}) from exc


class HasInspectionWorkMenu(BasePermission):
    message = "没有此检验作业的访问权限。"

    def has_permission(self, request, view):
        user = request.user
        if not user.is_authenticated or not user.account_is_available() or user.must_change_password:
            return False
        return user.is_superuser or user.effective_roles().filter(
            menus__code=view.menu_code, menus__menu_type="MENU",
        ).exists()


class ProcessSamplingSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProcessSamplingItem
        fields = (
            "id", "inspection_type", "source_row_id", "task_card_id", "work_order_id", "process_id",
            "task_card_no", "shop_task_no", "product_code", "product_name", "product_spec",
            "process_code", "process_name", "source_created_at", "imported_at",
        )
        read_only_fields = fields


class SamplingViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ProcessSamplingSerializer
    permission_classes = [HasInspectionWorkMenu]
    pagination_class = StandardPagination
    filter_backends = [filters.SearchFilter]
    search_fields = [
        "source_row_id", "task_card_no", "shop_task_no", "product_code", "product_name",
        "product_spec", "process_code", "process_name",
    ]

    def get_queryset(self):
        return ProcessSamplingItem.objects.filter(inspection_type=self.inspection_type)

    def filter_queryset(self, queryset):
        # 关键词只筛选列表，不影响按主键查看记录。
        return super().filter_queryset(queryset.filter(execution_order__isnull=True)) if self.action == "list" else queryset

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        response.data = {"code": 0, "msg": "", "data": response.data}
        return response

    @action(detail=True, methods=['post'], url_path='standard-preview')
    def standard_preview(self, request, pk=None):
        source = self.get_object()
        payload = ProcessPreviewInput(data=request.data)
        payload.is_valid(raise_exception=True)
        return _success(_invoke(preview_process_execution, inspection_type=self.inspection_type, source_id=source.pk,
                                scope=ProcessStandardScope(**payload.validated_data['scope'])))

    take_serializer_class = ProcessTakeInput

    def validate_take_payload(self, data):
        payload = self.take_serializer_class(data=data)
        payload.is_valid(raise_exception=True)
        return dict(payload.validated_data)

    @action(detail=True, methods=['post'])
    def take(self, request, pk=None):
        source = self.get_object()
        data = self.validate_take_payload(request.data)
        data['scope'] = ProcessStandardScope(**data['scope'])
        data['sample_quantity'] = data.pop('sample_count')
        order = _invoke(create_process_execution, inspection_type=self.inspection_type, source_id=source.pk,
                        actor=request.user, **data)
        # 取样岗位不自动拥有检验详情/结果权限。
        return _success({'id': order.pk}, status=201)


class ProcessInspectionSerializer(serializers.ModelSerializer):
    source = ProcessSamplingSerializer(read_only=True)
    sample_count = serializers.IntegerField(source='sample_quantity', read_only=True)

    class Meta:
        model = ProcessExecutionOrder
        fields = ('id', 'source', 'status', 'judgement', 'submitted_quantity', 'unit',
                  'sample_count', 'created_at', 'completed_at')
        read_only_fields = fields


class InspectionViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ProcessInspectionSerializer
    permission_classes = [HasInspectionWorkMenu]
    pagination_class = StandardPagination
    filter_backends = [filters.SearchFilter]
    search_fields = ('source__source_row_id', 'source__task_card_no', 'source__shop_task_no',
                     'source__product_code', 'source__product_name', 'source__process_name')

    def get_queryset(self):
        return ProcessExecutionOrder.objects.filter(source__inspection_type=self.inspection_type).select_related(
            'source',
        ).order_by('-pk')

    def filter_queryset(self, queryset):
        if self.action != 'list':
            return queryset
        state = self.request.query_params.get('status')
        if state not in (None, '', 'OPEN', 'COMPLETED'):
            raise ValidationError({'status': '未知的检验状态'})
        if state:
            queryset = queryset.filter(status=state)
        return super().filter_queryset(queryset)

    def _detail(self, order):
        return {
            **self.get_serializer(order).data,
            'standard_snapshot': order.standard_snapshot,
            'samples': [
                {'number': sample.number, 'judgement': sample.judgement, 'revision': sample.revision,
                 'results': {str(point.item_id): {'value': point.value, 'result': point.judgement}
                             for point in sample.results.all()}}
                for sample in order.samples.order_by('number').prefetch_related('results')
            ],
        }

    def retrieve(self, request, *args, **kwargs):
        return _success(self._detail(self.get_object()))

    @action(detail=True, methods=['post'])
    def record(self, request, pk=None):
        order = self.get_object()
        payload = ProcessRecordInput(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        points = []
        for key, point in data['results'].items():
            if not (key.isascii() and key.isdecimal() and 1 <= len(key) <= 19 and key[0] != '0'):
                raise ValidationError({'results': '项目编号无效'})
            points.append({'item_id': int(key), 'value': point['value'], 'judgement': point['result']})
        _invoke(record_process_sample, inspection_type=self.inspection_type,
                order_id=order.pk, sample_number=data['sample_number'],
                results=points, actor=request.user, revision=data['revision'], reason=data['reason'])
        return _success(self._detail(self.get_object()))

    @action(detail=True, methods=['post'])
    def complete(self, request, pk=None):
        order = _invoke(complete_process_execution, inspection_type=self.inspection_type,
                        order_id=self.get_object().pk, actor=request.user)
        return _success(self._detail(order))


class InspectionCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = InspectionCategory
        fields = read_only_fields = ('id', 'name', 'code')


class CategoryViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = InspectionCategorySerializer
    permission_classes = [HasInspectionWorkMenu]
    pagination_class = StandardPagination
    filter_backends = [filters.SearchFilter]
    search_fields = ('name', 'code')

    def get_queryset(self):
        return inspection_categories(inspection_type=self.inspection_type).order_by('code', 'pk')


class ProcessSamplingViewSet(SamplingViewSet):
    inspection_type = ProcessSamplingItem.InspectionType.PROCESS
    menu_code = 'qc_process_sampling'


class LastPieceSamplingViewSet(SamplingViewSet):
    inspection_type = ProcessSamplingItem.InspectionType.LAST_PIECE
    menu_code = 'qc_last_piece_sampling'


class ProcessInspectionViewSet(InspectionViewSet):
    inspection_type = ProcessSamplingItem.InspectionType.PROCESS
    menu_code = 'qc_process_inspection'


class LastPieceInspectionViewSet(InspectionViewSet):
    inspection_type = ProcessSamplingItem.InspectionType.LAST_PIECE
    menu_code = 'qc_last_piece_inspection'


class ProcessCategoryViewSet(CategoryViewSet):
    inspection_type = ProcessSamplingViewSet.inspection_type
    menu_code = ProcessSamplingViewSet.menu_code


class LastPieceCategoryViewSet(CategoryViewSet):
    inspection_type = LastPieceSamplingViewSet.inspection_type
    menu_code = LastPieceSamplingViewSet.menu_code
