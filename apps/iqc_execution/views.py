from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.http import content_disposition_header
from django.utils.dateparse import parse_date
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response

from apps.masterdata.models import Supplier

from .attachment_validation import BoundedAttachmentUpload
from .attachments import point_attachments, remove_attachment, upload_attachment
from .models import IncomingInspection, InspectionAttachment, PurchaseArrival
from .services import (available_categories, complete_inspection, failure, record_sample,
                       sampling_fingerprint, sampling_plan, take_samples)


def wrapped(data, http=200):
    return Response({'code': 0, 'data': data}, status=http)


def wrapped_error(code, detail, http):
    """与项目其他接口一致的错误结构，供取样类别参数校验使用。"""
    return Response({'code': code, 'detail': detail}, status=http)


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


class ManualArrivalSerializer(ArrivalSerializer):
    class Meta(ArrivalSerializer.Meta):
        read_only_fields = [*ArrivalSerializer.Meta.read_only_fields, 'supplier_name']

    def validate(self, attrs):
        supplier = Supplier.objects.filter(code=attrs['supplier_code'], is_active=True).values('code', 'name').first()
        if supplier is None:
            raise serializers.ValidationError({'supplier_code': '请选择已启用的供应商。'})
        attrs['supplier_code'] = supplier['code']
        attrs['supplier_name'] = supplier['name']
        return attrs


class SupplierOptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = ['id', 'code', 'name']
        read_only_fields = fields


class MethodCount(serializers.Serializer):
    id = serializers.IntegerField(min_value=1)
    sample_count = serializers.IntegerField(min_value=0)


class SamplingInput(serializers.Serializer):
    methods = MethodCount(many=True, allow_empty=False, max_length=100)
    fingerprint = serializers.RegexField(r'\A[0-9a-f]{64}\Z', required=False)
    # 取样前选定的检验类别，决定带出哪些检验方法；不传时按全部可用类别（兼容历史调用）。
    category_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)


class PointResult(serializers.Serializer):
    # 必填项取决于质检单冻结的项目类型，由执行服务校验。
    value = serializers.CharField(required=False, allow_blank=True, max_length=500)
    result = serializers.ChoiceField(required=False, choices=['OK', 'NG'])


class SampleResultInput(serializers.Serializer):
    results = serializers.DictField(child=PointResult(), allow_empty=False)
    reason = serializers.CharField(required=False, allow_blank=True, default='', max_length=500)


class AttachmentMetadata(serializers.ModelSerializer):
    uploaded_by = serializers.IntegerField(source='uploaded_by_id')

    class Meta:
        model = InspectionAttachment
        fields = ['id', 'filename', 'content_type', 'size', 'uploaded_at', 'uploaded_by']
        read_only_fields = fields


class AttachmentUploadInput(serializers.Serializer):
    file = serializers.FileField()
    reason = serializers.CharField(required=False, allow_blank=True, default='', max_length=500)


class AttachmentRemoveInput(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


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
    serializer_class = ManualArrivalSerializer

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

    @action(detail=False, methods=['get'], url_path='supplier-options', serializer_class=SupplierOptionSerializer)
    def supplier_options(self, request):
        qs = Supplier.objects.filter(is_active=True).order_by('code', 'id').values('id', 'code', 'name')
        if term := request.query_params.get('search', '').strip():
            qs = qs.filter(Q(code__icontains=term) | Q(name__icontains=term))
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    @action(detail=True, methods=['get', 'post'])
    def sampling(self, request, pk=None):
        arrival = self.get_object()
        if request.method == 'GET':
            raw = request.query_params.get('category_id')
            try:
                category_id = int(raw) if raw not in (None, '') else None
                if category_id is not None and category_id < 1:
                    raise ValueError
            except ValueError:
                return wrapped_error('category_invalid', '检验类别参数无效。', status.HTTP_400_BAD_REQUEST)
            categories = available_categories(arrival)
            if category_id is not None and category_id not in {row['id'] for row in categories}:
                return wrapped_error('category_invalid', '所选检验类别不适用于该到货。', status.HTTP_400_BAD_REQUEST)
            plan = sampling_plan(arrival, category_id)
            methods = [{k: v for k, v in m.items() if k != 'items'} for m in plan]
            return wrapped({'categories': categories, 'category_id': category_id, 'methods': methods,
                            'received_qty': arrival.received_qty, 'fingerprint': sampling_fingerprint(plan)})
        serializer = SamplingInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        doc = take_samples(arrival.pk, serializer.validated_data['methods'], request.user,
                           fingerprint=serializer.validated_data.get('fingerprint'),
                           category_id=serializer.validated_data.get('category_id'))
        return wrapped({'id': doc.pk, 'number': doc.number}, status.HTTP_201_CREATED)


class Inspections(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated, IncomingPermissions]
    menu_code = 'qc_iqc_execution.inspection'
    http_method_names = ['get', 'put', 'post', 'delete', 'head', 'options']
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

    @action(detail=True, methods=['get', 'post'], parser_classes=[MultiPartParser],
            url_path=r'samples/(?P<sample_id>[0-9]{1,18})/items/(?P<item_id>[0-9]{1,18})/attachments')
    def attachments(self, request, pk=None, sample_id=None, item_id=None):
        if request.method in ('GET', 'HEAD'):
            rows = point_attachments(pk, sample_id, item_id).only(*AttachmentMetadata.Meta.fields[:-1], 'uploaded_by_id')
            return wrapped(AttachmentMetadata(rows, many=True).data)
        request.upload_handlers.insert(0, BoundedAttachmentUpload(request))
        serializer = AttachmentUploadInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        attachment = upload_attachment(pk, sample_id, item_id, actor=request.user, **serializer.validated_data)
        return wrapped(AttachmentMetadata(attachment).data, status.HTTP_201_CREATED)

    @action(detail=True, methods=['get', 'delete'], parser_classes=[JSONParser],
            url_path=r'samples/(?P<sample_id>[0-9]{1,18})/items/(?P<item_id>[0-9]{1,18})/attachments/(?P<attachment_id>[0-9]{1,18})')
    def attachment_file(self, request, pk=None, sample_id=None, item_id=None, attachment_id=None):
        if request.method == 'DELETE':
            serializer = AttachmentRemoveInput(data=request.data)
            serializer.is_valid(raise_exception=True)
            remove_attachment(pk, sample_id, item_id, attachment_id, actor=request.user, **serializer.validated_data)
            return Response(status=status.HTTP_204_NO_CONTENT)
        fields = ['filename', 'size'] if request.method == 'HEAD' else ['filename', 'size', 'content']
        attachment = get_object_or_404(point_attachments(pk, sample_id, item_id).only(*fields), pk=attachment_id)
        response = HttpResponse(b'' if request.method == 'HEAD' else bytes(attachment.content),
                                content_type='application/octet-stream')
        response['Content-Disposition'] = content_disposition_header(True, attachment.filename)
        response['Content-Length'] = str(attachment.size)
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response
