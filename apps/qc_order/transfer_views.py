"""只登记和检验移库单明细批次，不执行库存移转、不放行、不操作 MES。"""
from functools import partial

from rest_framework import serializers

from .manual_registration import TRANSFER, register_manual
from .manual_registration_views import (
    ManualInspectionViewSet, ManualRegistrationInput, ManualRegistrationViewSet, ManualSamplingViewSet,
    ManualSourceSerializer, manual_search_fields,
)
from .views import CategoryViewSet, ProcessInspectionSerializer


TRANSFER_TYPE = TRANSFER.inspection_type
WAREHOUSE_FIELDS = ('from_warehouse', 'to_warehouse')
SEARCH_FIELDS = (*manual_search_fields(TRANSFER_TYPE), *(f'transfer__{name}' for name in WAREHOUSE_FIELDS))


class TransferSourceSerializer(ManualSourceSerializer):
    inspection_type = TRANSFER_TYPE
    registration_fields = ManualSourceSerializer.registration_fields | {
        name: (serializers.CharField, {}) for name in WAREHOUSE_FIELDS
    }

    class Meta(ManualSourceSerializer.Meta):
        fields = read_only_fields = (*ManualSourceSerializer.Meta.fields, *WAREHOUSE_FIELDS)


class WarehouseInput(serializers.CharField):
    def to_internal_value(self, data):
        # DRF CharField otherwise coerces numbers to text.
        if not isinstance(data, str):
            self.fail('invalid')
        return super().to_internal_value(data)


class TransferRegistrationInput(ManualRegistrationInput):
    from_warehouse = WarehouseInput(max_length=128)
    to_warehouse = WarehouseInput(max_length=128)


class TransferRegistrationViewSet(ManualRegistrationViewSet):
    menu_code = 'qc_transfer_register'
    inspection_type = TRANSFER_TYPE
    serializer_class = TransferSourceSerializer
    input_serializer_class = TransferRegistrationInput
    search_fields = SEARCH_FIELDS
    register = staticmethod(partial(register_manual, kind=TRANSFER))


class TransferSamplingViewSet(ManualSamplingViewSet):
    menu_code = 'qc_transfer_sampling'
    inspection_type = TRANSFER_TYPE
    serializer_class = TransferSourceSerializer
    search_fields = SEARCH_FIELDS
    registration_label = TRANSFER.registration_label


class TransferInspectionSerializer(ProcessInspectionSerializer):
    source = TransferSourceSerializer(read_only=True)


class TransferInspectionViewSet(ManualInspectionViewSet):
    menu_code = 'qc_transfer_inspection'
    inspection_type = TRANSFER_TYPE
    serializer_class = TransferInspectionSerializer
    search_fields = tuple(f'source__{field}' for field in SEARCH_FIELDS)


class TransferCategoryViewSet(CategoryViewSet):
    menu_code = TransferSamplingViewSet.menu_code
    inspection_type = TRANSFER_TYPE
