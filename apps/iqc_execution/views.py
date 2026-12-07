from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response

from .models import IncomingInspection, PurchaseArrival
from .services import complete_inspection, failure, record_sample, sampling_plan, take_samples


def wrapped(data, http=200):
    return Response({'code': 0, 'data': data}, status=http)


class ArrivalSerializer(serializers.ModelSerializer):
    material_code = serializers.CharField(source='material.code', read_only=True)
    material_name = serializers.CharField(source='material.name', read_only=True)
    material_spec = serializers.CharField(source='material.spec', read_only=True)
    inspection_id = serializers.IntegerField(source='inspection.pk', read_only=True, default=None)
    inspection_number = serializers.CharField(source='inspection.number', read_only=True, default=None)
    sampled_at = serializers.DateTimeField(source='inspection.sampled_at', read_only=True, default=None)

    class Meta:
        model = PurchaseArrival
        fields = ['id', 'po_number', 'project_name', 'material', 'material_code', 'material_name', 'material_spec',
                  'supplier_code', 'supplier_name', 'expected_date', 'received_qty', 'received_at', 'lot_no',
                  'inspection_id', 'inspection_number', 'sampled_at', 'source_system']
        read_only_fields = ['source_system']

    def validate_material(self, material):
        if material.status != 'ENABLED':
            raise serializers.ValidationError('请选择启用的物料。')
        return material


class MethodCount(serializers.Serializer):
    id = serializers.IntegerField(min_value=1)
    sample_count = serializers.IntegerField(min_value=0)


class SamplingInput(serializers.Serializer):
    methods = MethodCount(many=True, allow_empty=False, max_length=100)


class PointResult(serializers.Serializer):
    value = serializers.CharField(max_length=500)
    result = serializers.ChoiceField(choices=['OK', 'NG'])


class SampleResultInput(serializers.Serializer):
    results = serializers.DictField(child=PointResult(), allow_empty=False)
    reason = serializers.CharField(required=False, allow_blank=True, default='', max_length=500)


class InspectionSerializer(serializers.ModelSerializer):
    po_number = serializers.CharField(source='arrival.po_number')
    project_name = serializers.CharField(source='arrival.project_name')
    material_code = serializers.CharField(source='arrival.material.code')
    material_name = serializers.CharField(source='arrival.material.name')
    supplier_code = serializers.CharField(source='arrival.supplier_code')
    supplier_name = serializers.CharField(source='arrival.supplier_name')
    lot_no = serializers.CharField(source='arrival.lot_no')
    received_qty = serializers.IntegerField(source='arrival.received_qty')

    class Meta:
        model = IncomingInspection
        fields = ['id', 'number', 'status', 'po_number', 'project_name', 'material_code', 'material_name',
                  'supplier_code', 'supplier_name', 'lot_no', 'sampled_at', 'received_qty', 'completed_at']


class InspectionDetail(InspectionSerializer):
    methods = serializers.SerializerMethodField()

    class Meta(InspectionSerializer.Meta):
        fields = InspectionSerializer.Meta.fields + ['methods']

    def get_methods(self, doc):
        data = []
        for method in doc.methods.all():
            samples = [dict(id=s.pk, number=s.number, result=s.result, recorded_at=s.recorded_at, results=s.results)
                       for s in method.samples.all()]
            results = {s['result'] for s in samples}
            result = 'NG' if 'NG' in results else ('OK' if results == {'OK'} else '')
            data.append(dict(id=method.pk, method_name=method.method_name, sample_count=method.sample_count,
                             result=result, items=method.items, samples=samples))
        return data


class IncomingPermissions(BasePermission):
    message = '当前角色没有该来料业务权限。'

    def has_permission(self, request, view):
        user = request.user
        if user.is_superuser:
            return True
        codes = {view.menu_code}
        # 已有检验授权者可以只读查询已生成的来料质检单，不同时授予取样写入。
        if view.menu_code.endswith('.sampling') and request.method == 'GET' and view.action in ('list', 'retrieve'):
            codes.add('qc_iqc_execution.inspection')
        return user.effective_roles().filter(menus__code__in=codes).exists()


class Arrivals(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, IncomingPermissions]
    menu_code = 'qc_iqc_execution.sampling'
    http_method_names = ['get', 'post', 'head', 'options']
    serializer_class = ArrivalSerializer

    def get_queryset(self):
        qs = PurchaseArrival.objects.select_related('material', 'inspection').order_by('-received_at', '-pk')
        if term := self.request.query_params.get('search', '').strip():
            qs = qs.filter(Q(po_number__icontains=term) | Q(material__name__icontains=term) |
                           Q(material__code__icontains=term) | Q(supplier_code__icontains=term) | Q(lot_no__icontains=term))
        state = self.request.query_params.get('status')
        if state in ('UNSAMPLED', 'SAMPLED'):
            qs = qs.filter(inspection__isnull=state == 'UNSAMPLED')
        return qs

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(created_by=request.user)
        return wrapped(serializer.data, status.HTTP_201_CREATED)

    @action(detail=True, methods=['get', 'post'])
    def sampling(self, request, pk=None):
        arrival = self.get_object()
        if request.method == 'GET':
            methods = [{k: v for k, v in m.items() if k != 'items'} for m in sampling_plan(arrival)]
            return wrapped({'methods': methods, 'received_qty': arrival.received_qty})
        serializer = SamplingInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        doc = take_samples(arrival.pk, serializer.validated_data['methods'], request.user)
        return wrapped({'id': doc.pk, 'number': doc.number}, status.HTTP_201_CREATED)


class Inspections(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated, IncomingPermissions]
    menu_code = 'qc_iqc_execution.inspection'
    http_method_names = ['get', 'put', 'post', 'head', 'options']
    serializer_class = InspectionSerializer

    def get_queryset(self):
        qs = IncomingInspection.objects.select_related('arrival__material').order_by('-sampled_at', '-pk')
        if self.action != 'list':
            return qs.prefetch_related('methods__samples')
        params = self.request.query_params
        if state := params.get('status'):
            if state not in ('PENDING', 'OK', 'NG'):
                failure('无效的质检状态。')
            qs = qs.filter(status=state)
        elif params.get('include_completed') not in ('true', '1'):
            qs = qs.filter(status='PENDING')
        if term := params.get('search', '').strip():
            qs = qs.filter(Q(number__icontains=term) | Q(arrival__po_number__icontains=term) |
                           Q(arrival__material__name__icontains=term) | Q(arrival__material__code__icontains=term) |
                           Q(arrival__supplier_code__icontains=term) | Q(arrival__lot_no__icontains=term))
        for name, op in [('start_date', 'gte'), ('end_date', 'lte')]:
            if raw := params.get(name):
                try:
                    parsed = parse_date(raw)
                except ValueError:
                    parsed = None
                if not parsed:
                    failure('日期请使用 YYYY-MM-DD。')
                qs = qs.filter(**{f'sampled_at__date__{op}': parsed})
        return qs

    def retrieve(self, request, *args, **kwargs):
        return wrapped(InspectionDetail(self.get_object()).data)

    @action(detail=True, methods=['put'], url_path=r'samples/(?P<sample_id>\d+)')
    def sample(self, request, pk=None, sample_id=None):
        doc = get_object_or_404(IncomingInspection, pk=pk)
        serializer = SampleResultInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        record_sample(doc.pk, sample_id, actor=request.user, **serializer.validated_data)
        return self.retrieve(request)

    @action(detail=True, methods=['post'])
    def complete(self, request, pk=None):
        doc = get_object_or_404(IncomingInspection, pk=pk)
        complete_inspection(doc.pk, request.user)
        return self.retrieve(request)
