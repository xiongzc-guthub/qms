"""仅登记和检验销售退货单明细批次，不收货、不操作库存、销售单或 MES。"""
from functools import partial

from rest_framework import serializers

from .manual_registration import SALES_RETURN, register_manual
from .manual_registration_views import (
    ManualInspectionViewSet, ManualRegistrationInput, ManualRegistrationViewSet, ManualSamplingViewSet,
    ManualSourceSerializer, manual_search_fields,
)
from .views import CategoryViewSet, ProcessInspectionSerializer


SALES_RETURN_TYPE = SALES_RETURN.inspection_type
SEARCH_FIELDS = (*manual_search_fields(SALES_RETURN_TYPE), 'sales_return__sales_order_no')


class SalesReturnSourceSerializer(ManualSourceSerializer):
    inspection_type = SALES_RETURN_TYPE
    registration_fields = ManualSourceSerializer.registration_fields | {
        'sales_order_no': (serializers.CharField, {}),
    }

    class Meta(ManualSourceSerializer.Meta):
        fields = read_only_fields = (*ManualSourceSerializer.Meta.fields, 'sales_order_no')


class SalesOrderNoInput(serializers.CharField):
    def to_internal_value(self, data):
        # 原销售订单号必须以文本传入，避免数字转换丢失前导零。
        if not isinstance(data, str):
            self.fail('invalid')
        return super().to_internal_value(data)


class SalesReturnRegistrationInput(ManualRegistrationInput):
    sales_order_no = SalesOrderNoInput(max_length=128)


class SalesReturnRegistrationViewSet(ManualRegistrationViewSet):
    menu_code = 'qc_sales_return_register'
    inspection_type = SALES_RETURN_TYPE
    serializer_class = SalesReturnSourceSerializer
    input_serializer_class = SalesReturnRegistrationInput
    search_fields = SEARCH_FIELDS
    register = staticmethod(partial(register_manual, kind=SALES_RETURN))


class SalesReturnSamplingViewSet(ManualSamplingViewSet):
    menu_code = 'qc_sales_return_sampling'
    inspection_type = SALES_RETURN_TYPE
    serializer_class = SalesReturnSourceSerializer
    search_fields = SEARCH_FIELDS
    registration_label = SALES_RETURN.registration_label


class SalesReturnInspectionSerializer(ProcessInspectionSerializer):
    source = SalesReturnSourceSerializer(read_only=True)


class SalesReturnInspectionViewSet(ManualInspectionViewSet):
    menu_code = 'qc_sales_return_inspection'
    inspection_type = SALES_RETURN_TYPE
    serializer_class = SalesReturnInspectionSerializer
    search_fields = tuple(f'source__{field}' for field in SEARCH_FIELDS)


class SalesReturnCategoryViewSet(CategoryViewSet):
    menu_code = SalesReturnSamplingViewSet.menu_code
    inspection_type = SALES_RETURN_TYPE
