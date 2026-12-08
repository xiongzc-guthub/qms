"""仅在 QMS 内登记和检验发货单明细批次，不操作 MES 或整单放行。"""
from functools import partial

from .manual_registration import SHIPMENT, register_manual
from .manual_registration_views import (
    ManualInspectionViewSet, ManualRegistrationViewSet, ManualSamplingViewSet, ManualSourceSerializer,
    manual_search_fields,
)
from .views import CategoryViewSet, ProcessInspectionSerializer


SHIPMENT_TYPE = SHIPMENT.inspection_type
SEARCH_FIELDS = manual_search_fields(SHIPMENT_TYPE)


class ShipmentSourceSerializer(ManualSourceSerializer):
    inspection_type = SHIPMENT_TYPE


class ShipmentRegistrationViewSet(ManualRegistrationViewSet):
    menu_code = 'qc_shipment_register'
    inspection_type = SHIPMENT_TYPE
    serializer_class = ShipmentSourceSerializer
    search_fields = SEARCH_FIELDS
    register = staticmethod(partial(register_manual, kind=SHIPMENT))


class ShipmentSamplingViewSet(ManualSamplingViewSet):
    menu_code = 'qc_shipment_sampling'
    inspection_type = SHIPMENT_TYPE
    serializer_class = ShipmentSourceSerializer
    search_fields = SEARCH_FIELDS
    registration_label = SHIPMENT.registration_label


class ShipmentInspectionSerializer(ProcessInspectionSerializer):
    source = ShipmentSourceSerializer(read_only=True)


class ShipmentInspectionViewSet(ManualInspectionViewSet):
    menu_code = 'qc_shipment_inspection'
    inspection_type = SHIPMENT_TYPE
    serializer_class = ShipmentInspectionSerializer
    search_fields = tuple(f'source__{field}' for field in SEARCH_FIELDS)


class ShipmentCategoryViewSet(CategoryViewSet):
    menu_code = ShipmentSamplingViewSet.menu_code
    inspection_type = SHIPMENT_TYPE
