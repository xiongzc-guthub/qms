"""外部采购到货适配边界。待确认来源及专用账号后挂载接口。"""
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.masterdata.models import Material
from .models import PurchaseArrival
from .views import ArrivalSerializer


@transaction.atomic
def import_purchase_arrival(*, source_system, external_id, material_code, payload, actor):
    """以外部来源+到货明细ID幂等入库；重试返回原行，不覆写已处理到货。"""
    source_system, external_id = source_system.strip().lower(), external_id.strip()
    if not source_system or source_system == 'manual' or len(source_system) > 32 or not external_id or len(external_id) > 128:
        raise ValidationError('外部来源或到货明细标识无效。')
    existing = PurchaseArrival.objects.filter(source_system=source_system, external_id=external_id).first()
    if existing:
        return existing, False
    material = Material.objects.filter(code=material_code).first()
    if not material:
        raise ValidationError({'material_code': '到货物料编码尚未建立映射。'})
    serializer = ArrivalSerializer(data={**payload, 'material': material.pk})
    serializer.is_valid(raise_exception=True)
    return PurchaseArrival.objects.get_or_create(source_system=source_system, external_id=external_id,
                                                  defaults={**serializer.validated_data, 'created_by': actor})
