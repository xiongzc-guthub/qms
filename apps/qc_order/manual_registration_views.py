"""本地手工送检的公共 API；来源类型由具体视图固定。"""
from rest_framework import filters, mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.core.pagination import StandardPagination
from apps.masterdata.models import Material

from .execution_api import ProcessPreviewInput
from .execution_models import MAX_SAMPLE_QUANTITY
from .execution_services import ProcessExecutionError
from .models import MANUAL_SOURCE_RELATIONS, ProcessSamplingItem
from .views import HasInspectionWorkMenu, InspectionViewSet, SamplingViewSet, _success


def manual_search_fields(inspection_type):
    relation = MANUAL_SOURCE_RELATIONS[inspection_type]
    return (f'{relation}__document_no', f'{relation}__line_no', f'{relation}__lot_no',
            'product_code', 'product_name', 'product_spec')


def _manual_sources(inspection_type):
    relation = MANUAL_SOURCE_RELATIONS[inspection_type]
    return ProcessSamplingItem.objects.filter(
        inspection_type=inspection_type, **{f'{relation}__isnull': False},
    ).select_related(relation)


class ManualSourceSerializer(serializers.ModelSerializer):
    source_label = serializers.SerializerMethodField()
    registration_fields = {
        'document_no': (serializers.CharField, {}),
        'line_no': (serializers.CharField, {}),
        'lot_no': (serializers.CharField, {}),
        'material_id': (serializers.IntegerField, {}),
        'submitted_quantity': (serializers.DecimalField, {'max_digits': 18, 'decimal_places': 6}),
        'unit': (serializers.CharField, {}),
        'registered_at': (serializers.DateTimeField, {}),
    }

    def get_source_label(self, obj):
        return 'QMS 本地登记'

    class Meta:
        model = ProcessSamplingItem
        fields = read_only_fields = ('id', 'inspection_type', 'source_label', 'document_no', 'line_no', 'lot_no',
                                     'material_id', 'product_code', 'product_name', 'product_spec',
                                     'submitted_quantity', 'unit', 'registered_at')

    def build_unknown_field(self, field_name, model_class):
        if field_name in self.registration_fields:
            # ModelSerializer 按 Meta 字段顺序构建字段；只为明确的明细字段提供声明。
            field_class, options = self.registration_fields[field_name]
            relation = MANUAL_SOURCE_RELATIONS[self.inspection_type]
            return field_class, {'source': f'{relation}.{field_name}', 'read_only': True, **options}
        return super().build_unknown_field(field_name, model_class)


class ManualRegistrationInput(serializers.Serializer):
    document_no = serializers.CharField(max_length=128)
    line_no = serializers.CharField(max_length=64)
    lot_no = serializers.CharField(max_length=128)
    material_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    submitted_quantity = serializers.DecimalField(max_digits=18, decimal_places=6)
    unit = serializers.CharField(max_length=32)


class _MaterialSearch:
    search_fields = ('code', 'name', 'spec')


class ManualRegistrationViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    permission_classes = [HasInspectionWorkMenu]
    pagination_class = StandardPagination
    filter_backends = [filters.SearchFilter]

    def get_queryset(self):
        return _manual_sources(self.inspection_type)

    input_serializer_class = ManualRegistrationInput

    def create(self, request):
        payload = self.input_serializer_class(data=request.data)
        payload.is_valid(raise_exception=True)
        try:
            registration = self.register(actor=request.user, **payload.validated_data)
        except ProcessExecutionError as exc:
            error = {'detail': str(exc), 'reason_code': exc.code}
            if exc.code == 'duplicate_registration':
                return Response(error, status=409)
            raise ValidationError(error) from exc
        return _success(self.get_serializer(registration.source).data, status=201)

    @action(detail=False, methods=['get'])
    def materials(self, request):
        materials = Material.objects.filter(status='ENABLED').order_by('code', 'pk')
        selected = filters.SearchFilter().filter_queryset(request, materials, _MaterialSearch)
        page = self.paginate_queryset(selected.values('id', 'code', 'name', 'spec', 'unit'))
        return self.get_paginated_response(page)


class ManualTakeInput(ProcessPreviewInput):
    fingerprint = serializers.RegexField(r'\A[0-9a-f]{64}\Z')
    sample_count = serializers.IntegerField(min_value=1, max_value=MAX_SAMPLE_QUANTITY)


class ManualSamplingViewSet(SamplingViewSet):
    take_serializer_class = ManualTakeInput

    def get_queryset(self):
        return _manual_sources(self.inspection_type)

    def validate_take_payload(self, data):
        validated = super().validate_take_payload(data)
        if any(key in data for key in ('submitted_quantity', 'unit')):
            raise ValidationError({'detail': f'{self.registration_label}量和单位来源于登记，不可在取样时覆盖',
                                   'reason_code': 'registered_quantity_immutable'})
        return validated


class ManualInspectionViewSet(InspectionViewSet):
    def get_queryset(self):
        relation = f'source__{MANUAL_SOURCE_RELATIONS[self.inspection_type]}'
        return super().get_queryset().filter(**{f'{relation}__isnull': False}).select_related(relation)
